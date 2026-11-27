"""The ai-batch dataset: its clips, the ledger, the skeleton and the rows of its index."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from dvrkit.manifest_bind_ledger import contract_version
from dvrkit.testmedia_ai_batch import (
    AD_HOC_ENDPOINT,
    ENDPOINT,
    LEDGER_ID,
    MANIFEST_ID,
    PLAN_ID,
    SHOTS,
    TAKES,
    AiBatch,
    ledger_document,
    skeleton_document,
)
from dvrkit.testmedia_dataset import DESCRIPTION_NAME, ClipJob, DatasetRecipe, DatasetWriter
from dvrkit.testmedia_kinds import Scale
from dvrkit.testmedia_maker import MadeClip
from testmedia_dataset_docs import FakeSource, ledger_errors, manifest_findings

RECIPE = AiBatch()
CLIP_NAMES = ["s01.mp4", "s02.mp4", "s03.mp4", "s04.mp4", "s05.mp4", "s06_a1.mp4", "s06_a2.mp4"]
SHOT_IDS = [f"s0{number}" for number in range(1, 9)]
STATES = {
    ("s01", 1): "verified",
    ("s02", 1): "verified",
    ("s03", 1): "fetched",
    ("s04", 1): "verified",
    ("s05", 1): "fetched",
    ("s06", 1): "failed",
    ("s06", 2): "verified",
    ("s07", 1): "refused",
    ("s08", 1): "pending",
}
Entry = dict[str, Any]


@pytest.fixture(params=[Scale.FULL, Scale.SMALL], ids=["full", "small"])
def scale(request: pytest.FixtureRequest) -> Scale:
    return Scale(request.param)


@pytest.fixture
def made(tmp_path: Path, scale: Scale) -> dict[str, MadeClip]:
    source = FakeSource(tmp_path)
    return {job.name: source.make(job.plan, tmp_path / job.name) for job in RECIPE.jobs(scale)}


@pytest.fixture
def ledger(made: dict[str, MadeClip]) -> dict[str, Any]:
    return ledger_document(made)


@pytest.fixture
def entries(ledger: dict[str, Any]) -> dict[tuple[str, int], Entry]:
    linked = [entry for entry in ledger["entries"] if "links" in entry]
    return {(entry["links"]["shot_id"], entry["attempt"]): entry for entry in linked}


@pytest.fixture
def shots(scale: Scale) -> dict[str, dict[str, Any]]:
    listed: list[dict[str, Any]] = skeleton_document(scale)["shots"]  # type: ignore[assignment]
    return {shot["shot_id"]: shot for shot in listed}


class TestTheRecipe:
    def test_it_is_a_dataset_recipe_named_ai_batch(self) -> None:
        assert isinstance(RECIPE, DatasetRecipe)
        assert RECIPE.name == "ai-batch"

    def test_the_summary_tells_which_shots_have_no_clip(self) -> None:
        assert "Shot s06 has two attempts" in RECIPE.summary
        assert "s07 was refused" in RECIPE.summary
        assert "s08 is still pending" in RECIPE.summary

    def test_the_documents_are_a_ledger_and_a_skeleton(
        self, scale: Scale, made: dict[str, MadeClip]
    ) -> None:
        assert list(RECIPE.documents(scale, made)) == ["ledger.json", "skeleton.json"]


class TestTheClips:
    def test_there_are_seven_clips_with_the_names_a_bind_expects(self, scale: Scale) -> None:
        assert [job.name for job in RECIPE.jobs(scale)] == CLIP_NAMES

    def test_each_clip_is_of_the_kind_its_shot_needs(self, scale: Scale) -> None:
        kinds = [job.plan.kind.name for job in RECIPE.jobs(scale)]

        assert kinds == [
            "plain-24n1",
            "aac-32k-mono",
            "drift",
            "silent",
            "odd-size",
            "damaged",
            "plain-24n1",
        ]

    def test_every_clip_has_the_length_and_the_scale_asked_for(self, scale: Scale) -> None:
        plans = [job.plan for job in RECIPE.jobs(scale)]

        assert {plan.seconds for plan in plans} == {scale.default_seconds}
        assert {plan.scale for plan in plans} == {scale}

    def test_the_jobs_are_clip_jobs(self, scale: Scale) -> None:
        assert all(isinstance(job, ClipJob) for job in RECIPE.jobs(scale))

    def test_the_retry_looks_unlike_the_first_plain_clip_so_the_two_differ_in_bytes(
        self, scale: Scale
    ) -> None:
        first, retry = RECIPE.jobs(scale)[0].plan.kind, RECIPE.jobs(scale)[6].plan.kind

        assert first.name == retry.name
        assert first.title != retry.title
        assert first.palette != retry.palette

    def test_a_retry_keeps_what_the_kind_claims(self, scale: Scale) -> None:
        first, retry = RECIPE.jobs(scale)[0].plan, RECIPE.jobs(scale)[6].plan

        assert retry.expected() == first.expected()

    def test_a_scale_that_is_no_scale_is_refused(self) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small"):
            RECIPE.jobs("huge")  # type: ignore[arg-type]


class TestTheLedger:
    def test_it_is_valid_against_the_ledger_schema(self, ledger: dict[str, Any]) -> None:
        assert ledger_errors(ledger) == []

    def test_its_header_names_the_ledger_and_the_plan(self, ledger: dict[str, Any]) -> None:
        assert ledger["contract_version"] == contract_version()
        assert ledger["ledger_id"] == LEDGER_ID
        assert ledger["plan_id"] == PLAN_ID

    def test_every_submission_of_a_shot_names_the_plan_of_the_header(
        self, ledger: dict[str, Any]
    ) -> None:
        linked = [entry for entry in ledger["entries"] if "links" in entry]

        assert {entry["plan_id"] for entry in linked} == {PLAN_ID}

    def test_it_has_an_entry_for_each_submission_and_one_that_no_shot_asked_for(
        self, ledger: dict[str, Any]
    ) -> None:
        linked = [entry for entry in ledger["entries"] if "links" in entry]

        assert len(ledger["entries"]) == len(TAKES) + 1 == 10
        assert len(linked) == 9

    def test_each_submission_ended_in_the_state_its_story_needs(
        self, entries: dict[tuple[str, int], Entry]
    ) -> None:
        assert {key: entry["state"] for key, entry in entries.items()} == STATES

    def test_the_two_attempts_of_s06_are_told_apart_by_their_attempt_number(
        self, entries: dict[tuple[str, int], Entry]
    ) -> None:
        assert entries[("s06", 1)]["tool_use_id"] != entries[("s06", 2)]["tool_use_id"]
        assert entries[("s06", 1)]["step_id"] == entries[("s06", 2)]["step_id"] == "step-s06"

    def test_a_submission_that_fetched_a_file_lists_it_with_the_hash_and_size_of_the_clip(
        self, entries: dict[tuple[str, int], Entry], made: dict[str, MadeClip]
    ) -> None:
        file = entries[("s02", 1)]["files"][0]

        assert (file["path"], file["name"]) == ("s02.mp4", "s02.mp4")
        assert (file["bytes"], file["sha256"]) == (made["s02.mp4"].size, made["s02.mp4"].sha256)

    def test_a_finished_fetch_carries_a_probe_of_the_clip(
        self, entries: dict[tuple[str, int], Entry], made: dict[str, MadeClip]
    ) -> None:
        facts = made["s01.mp4"].facts

        assert entries[("s01", 1)]["files"][0]["probe"] == {
            "duration_s": round(facts.seconds, 3),
            "frames": facts.frames,
            "width": facts.width,
            "height": facts.height,
            "fps": facts.fps,
            "has_audio": True,
            "video_codec": "h264",
            "audio_codec": "aac",
        }

    def test_the_probe_of_a_silent_clip_has_no_audio_codec(
        self, entries: dict[tuple[str, int], Entry]
    ) -> None:
        probe = entries[("s04", 1)]["files"][0]["probe"]

        assert probe["has_audio"] is False
        assert "audio_codec" not in probe

    def test_a_download_that_broke_off_lists_its_file_without_a_probe(
        self, entries: dict[tuple[str, int], Entry], made: dict[str, MadeClip]
    ) -> None:
        file = entries[("s06", 1)]["files"][0]

        assert file["sha256"] == made["s06_a1.mp4"].sha256
        assert "probe" not in file

    def test_the_failed_attempt_says_why_and_is_not_charged(
        self, entries: dict[tuple[str, int], Entry]
    ) -> None:
        entry = entries[("s06", 1)]

        assert entry["error"] == {
            "kind": "download_interrupted",
            "message_redacted": "the connection closed before the whole file arrived",
        }
        assert (entry["usd_reserved"], entry["usd_charged"]) == (0.35, 0.0)

    def test_the_refused_shot_has_the_error_kind_and_no_file_and_no_request(
        self, entries: dict[tuple[str, int], Entry]
    ) -> None:
        entry = entries[("s07", 1)]

        assert entry["error"] == {
            "kind": "content_policy",
            "message_redacted": "the generator refused the prompt",
        }
        assert "files" not in entry
        assert "request_id" not in entry
        assert "ended_at" in entry

    def test_the_pending_shot_has_a_request_but_no_end_and_no_file(
        self, entries: dict[tuple[str, int], Entry]
    ) -> None:
        entry = entries[("s08", 1)]

        assert entry["request_id"] == "req_s08_a1"
        assert "ended_at" not in entry
        assert "files" not in entry
        assert "error" not in entry

    def test_only_a_delivered_file_is_charged(self, entries: dict[tuple[str, int], Entry]) -> None:
        charged = {key for key, entry in entries.items() if entry["usd_charged"] > 0}

        assert charged == {("s01", 1), ("s02", 1), ("s03", 1), ("s04", 1), ("s05", 1), ("s06", 2)}

    def test_the_submission_no_shot_asked_for_has_no_link_and_another_endpoint(
        self, ledger: dict[str, Any]
    ) -> None:
        ad_hoc = [entry for entry in ledger["entries"] if "links" not in entry]

        assert len(ad_hoc) == 1
        assert ad_hoc[0]["endpoint"] == AD_HOC_ENDPOINT != ENDPOINT
        assert ad_hoc[0]["state"] == "verified"
        assert ad_hoc[0]["usd_charged"] == ad_hoc[0]["usd_reserved"] > 0
        assert "step_id" not in ad_hoc[0]

    @pytest.mark.parametrize("key", ["tool_use_id", "input_sha256"])
    def test_every_entry_has_its_own_id_and_input_hash(
        self, ledger: dict[str, Any], key: str
    ) -> None:
        values = [entry[key] for entry in ledger["entries"]]

        assert len(set(values)) == len(values)

    def test_the_entries_follow_each_other_in_time_and_each_ends_after_it_started(
        self, ledger: dict[str, Any]
    ) -> None:
        started = [entry["started_at"] for entry in ledger["entries"]]
        spans = [(e["started_at"], e["ended_at"]) for e in ledger["entries"] if "ended_at" in e]

        assert started == sorted(started)
        assert all(begin < end for begin, end in spans)

    def test_the_ledger_is_dated_after_its_last_entry(self, ledger: dict[str, Any]) -> None:
        last = max(entry.get("ended_at", entry["started_at"]) for entry in ledger["entries"])

        assert ledger["created_at"] > last

    def test_the_same_clips_give_the_same_ledger(self, made: dict[str, MadeClip]) -> None:
        assert json.dumps(ledger_document(made)) == json.dumps(ledger_document(made))

    def test_a_clip_that_was_not_made_is_refused(self, made: dict[str, MadeClip]) -> None:
        del made["s03.mp4"]

        with pytest.raises(ValueError, match=r"made holds no clip named s03\.mp4"):
            ledger_document(made)

    def test_something_that_is_no_mapping_of_clips_is_refused(self) -> None:
        with pytest.raises(ValueError, match="made must map clip names to made clips"):
            ledger_document(None)  # type: ignore[arg-type]


class TestTheSkeleton:
    def test_the_manifest_checker_finds_nothing_in_it(self, scale: Scale) -> None:
        assert manifest_findings(skeleton_document(scale)) == ()

    def test_it_names_itself_and_the_plan_of_the_ledger(self, scale: Scale) -> None:
        skeleton = skeleton_document(scale)

        assert skeleton["manifest_id"] == MANIFEST_ID
        assert skeleton["sources"] == {"plan_id": PLAN_ID}

    def test_the_project_is_24_fps_at_the_size_of_the_plain_clip(self, scale: Scale) -> None:
        project: dict[str, Any] = skeleton_document(scale)["project"]  # type: ignore[assignment]
        size = (720, 1280) if scale is Scale.FULL else (144, 256)

        assert (project["timeline_fps"], project["width"], project["height"]) == (24, *size)
        assert (project["audio_rate"], project["language"]) == (48000, "en")
        assert project["disclosure"] == {"ai_generated": True}

    def test_it_plans_eight_shots_in_order(self, shots: dict[str, dict[str, Any]]) -> None:
        assert list(shots) == SHOT_IDS
        assert [shot["order"] for shot in shots.values()] == list(range(1, 9))

    def test_every_shot_is_planned_with_the_length_of_the_clips_and_no_file(
        self, scale: Scale, shots: dict[str, dict[str, Any]]
    ) -> None:
        assert {shot["status"] for shot in shots.values()} == {"planned"}
        assert {shot["origin"] for shot in shots.values()} == {"generated"}
        assert {shot["planned_s"] for shot in shots.values()} == {scale.default_seconds}
        assert not any("file" in shot or "sha256" in shot for shot in shots.values())

    def test_the_shots_ask_for_sound_except_the_two_that_expect_none(
        self, shots: dict[str, dict[str, Any]]
    ) -> None:
        assert {shot_id: shot["audio_content"] for shot_id, shot in shots.items()} == {
            shot_id: "none" if shot_id in ("s04", "s07") else "ambience" for shot_id in SHOT_IDS
        }

    def test_the_fields_bind_carries_over_are_on_some_shots(
        self, shots: dict[str, dict[str, Any]]
    ) -> None:
        assert shots["s01"]["criticality"] == "must"
        assert shots["s02"]["transition_in"] == "dissolve"
        assert (shots["s03"]["fallback"], shots["s03"]["continuity_from"]) == ("hold", "s02")
        assert shots["s06"]["note"] == "retried after a broken download"
        assert (shots["s07"]["criticality"], shots["s07"]["fallback"]) == ("may", "skip")

    def test_a_shot_without_such_fields_has_none_of_the_keys(
        self, shots: dict[str, dict[str, Any]]
    ) -> None:
        carried = {"criticality", "fallback", "transition_in", "continuity_from", "note"}

        assert carried.isdisjoint(shots["s04"])

    def test_every_shot_of_the_ledger_is_a_shot_of_the_skeleton(
        self, shots: dict[str, dict[str, Any]], ledger: dict[str, Any]
    ) -> None:
        linked = {entry["links"]["shot_id"] for entry in ledger["entries"] if "links" in entry}

        assert linked == set(shots)

    def test_the_shots_are_the_ones_the_module_lists(self) -> None:
        assert [shot.shot_id for shot in SHOTS] == SHOT_IDS

    def test_a_scale_that_is_no_scale_is_refused(self) -> None:
        with pytest.raises(ValueError, match="scale must be one of full, small"):
            skeleton_document("huge")  # type: ignore[arg-type]


class TestTheRows:
    def test_there_is_a_row_for_each_submission_and_the_two_without_clips_come_last(
        self, scale: Scale
    ) -> None:
        rows = RECIPE.rows(scale)

        assert [row.shot_id for row in rows] == [take.shot_id for take in TAKES]
        assert [row.file for row in rows[-2:]] == [None, None]

    def test_the_clip_rows_follow_the_clips(self, scale: Scale) -> None:
        files = [row.file for row in RECIPE.rows(scale) if row.file is not None]

        assert files == CLIP_NAMES

    def test_a_row_names_the_kind_of_its_clip(self, scale: Scale) -> None:
        kinds = {row.file: row.kind for row in RECIPE.rows(scale)}

        assert kinds["s03.mp4"] == "drift"
        assert kinds["s06_a1.mp4"] == "damaged"
        assert kinds[None] is None

    def test_what_a_clip_tests_is_what_its_kind_claims(self, scale: Scale) -> None:
        tests = {row.file: row.tests for row in RECIPE.rows(scale)}

        assert tests["s03.mp4"] == "Average 23.94 fps, container says 24."
        assert tests["s02.mp4"].startswith("Audio at 32 kHz with a single channel")

    def test_the_odd_size_row_names_the_size_of_the_scale(self, scale: Scale) -> None:
        tests = {row.file: row.tests for row in RECIPE.rows(scale)}
        size = "846x484" if scale is Scale.FULL else "170x98"

        assert tests["s05.mp4"].startswith(f"{size}: even sides")

    def test_the_two_attempts_say_which_one_they_are(self, scale: Scale) -> None:
        tests = {row.file: row.tests for row in RECIPE.rows(scale)}

        assert tests["s06_a1.mp4"].endswith("First attempt of s06: the download broke off halfway.")
        assert tests["s06_a2.mp4"].endswith("Second attempt of s06: the retry that worked.")

    def test_a_shot_without_a_clip_says_why_in_the_place_of_what_it_tests(
        self, scale: Scale
    ) -> None:
        tests = {row.shot_id: row.tests for row in RECIPE.rows(scale) if row.file is None}

        assert tests == {
            "s07": "The generator refused this shot, so no file exists.",
            "s08": "The generator has not answered yet, so no file exists.",
        }

    def test_the_statuses_of_the_shots_are_what_bind_should_make_of_them(
        self, scale: Scale
    ) -> None:
        statuses = {(row.shot_id, row.file): row.shot_status for row in RECIPE.rows(scale)}

        assert statuses[("s07", None)] == "refused"
        assert statuses[("s08", None)] == "missing"
        assert {status for (_, file), status in statuses.items() if file} == {"ok"}

    @pytest.mark.parametrize(
        ("file", "codes"),
        [
            ("s01.mp4", ["colour_untagged", "aac_audio"]),
            ("s02.mp4", ["colour_untagged", "aac_audio", "audio_rate"]),
            ("s03.mp4", ["frame_rate_drift", "colour_untagged", "aac_audio"]),
            ("s04.mp4", ["colour_untagged"]),
            ("s05.mp4", ["size_nonstandard", "aspect_differs", "colour_untagged", "aac_audio"]),
            (
                "s06_a1.mp4",
                ["frames_off_plan", "colour_untagged", "aac_audio", "frame_count_claim"],
            ),
            ("s06_a2.mp4", ["colour_untagged", "aac_audio"]),
        ],
    )
    def test_the_probe_findings_are_listed_in_the_order_dvr_probe_prints_them(
        self, scale: Scale, file: str, codes: list[str]
    ) -> None:
        probe = {row.file: [code for _, code in row.probe] for row in RECIPE.rows(scale)}

        assert probe[file] == codes

    def test_only_the_cut_off_clip_fails_the_probe(self, scale: Scale) -> None:
        failing = {
            row.file for row in RECIPE.rows(scale) if ("fail", "frames_off_plan") in row.probe
        }

        assert failing == {"s06_a1.mp4"}

    def test_the_shots_without_a_file_have_nothing_to_probe_or_prepare(self, scale: Scale) -> None:
        rows = [row for row in RECIPE.rows(scale) if row.file is None]

        assert [row.probe for row in rows] == [(), ()]
        assert {row.prepare for row in rows} == {"nothing: there is no file"}

    def test_a_clip_with_aac_sound_is_prepared_by_converting_it(self, scale: Scale) -> None:
        prepare = {row.file: row.prepare for row in RECIPE.rows(scale)}

        assert prepare["s01.mp4"] == "AAC sound to PCM"
        assert prepare["s02.mp4"] == "AAC sound to PCM, 32 kHz resampled to 48 kHz"
        assert prepare["s04.mp4"] == "stereo silence added at 48 kHz: there is no sound stream"

    def test_the_drifting_clip_is_also_re_timed_and_its_sound_fitted_to_the_new_picture(
        self, scale: Scale
    ) -> None:
        prepare = {row.file: row.prepare for row in RECIPE.rows(scale)}

        assert prepare["s03.mp4"] == (
            "AAC sound to PCM, fitted to the picture re-timed to a constant 24 fps in ProRes 422"
        )

    def test_the_bind_column_says_which_attempt_is_used(self, scale: Scale) -> None:
        bind = {row.file: row.bind for row in RECIPE.rows(scale)}

        assert bind["s06_a1.mp4"].startswith("passed over")
        assert bind["s06_a2.mp4"].startswith("ok as attempt 2")
        assert "not_verified_upstream" in bind["s03.mp4"]
        assert "not_verified_upstream" in bind["s05.mp4"]


class TestTheNotes:
    def test_the_first_note_says_which_clip_is_damaged_on_purpose(self, scale: Scale) -> None:
        assert RECIPE.notes(scale)[0].startswith("`s06_a1.mp4` is the one clip that is damaged")

    def test_the_second_note_counts_the_ledger_entries(self, scale: Scale) -> None:
        assert "`ledger.json` has ten entries: nine are linked to a shot" in RECIPE.notes(scale)[1]

    @pytest.mark.parametrize(
        ("chosen", "seconds", "size"),
        [(Scale.FULL, "4", "720x1280"), (Scale.SMALL, "1", "144x256")],
    )
    def test_the_last_note_gives_a_probe_command_with_the_numbers_of_the_scale(
        self, chosen: Scale, seconds: str, size: str
    ) -> None:
        command = f"dvr-probe s01.mp4 --planned-s {seconds} --fps 24 --size {size} --audio ambience"

        assert RECIPE.notes(chosen)[2] == f"To try the probe on one clip: `{command}`"


class TestThroughTheWriter:
    def test_the_dataset_is_written_with_its_four_documents(
        self, tmp_path: Path, scale: Scale
    ) -> None:
        written = DatasetWriter(FakeSource(tmp_path)).write(RECIPE, tmp_path / "set", scale)

        names = [file.path.name for file in written.files]
        assert names == [*CLIP_NAMES, "ledger.json", "skeleton.json", "INDEX.md", "dataset.json"]

    def test_the_index_has_a_row_for_every_file_and_for_both_shots_without_one(
        self, tmp_path: Path, scale: Scale
    ) -> None:
        DatasetWriter(FakeSource(tmp_path)).write(RECIPE, tmp_path / "set", scale)

        index = (tmp_path / "set" / "INDEX.md").read_text()
        assert all(f"| `{name}` |" in index for name in CLIP_NAMES)
        assert "| none | s07 |" in index
        assert "| none | s08 |" in index

    def test_the_ledger_on_disk_lists_the_hashes_of_the_files_on_disk(
        self, tmp_path: Path, scale: Scale
    ) -> None:
        DatasetWriter(FakeSource(tmp_path)).write(RECIPE, tmp_path / "set", scale)

        ledger = json.loads((tmp_path / "set" / "ledger.json").read_text())
        listed = {
            file["path"]: file["sha256"]
            for entry in ledger["entries"]
            for file in entry.get("files", [])
        }
        description = json.loads((tmp_path / "set" / DESCRIPTION_NAME).read_text())
        assert set(listed) == set(CLIP_NAMES)
        assert listed == {row["file"]: row["sha256"] for row in description["rows"] if row["file"]}
