"""dvr-manifest bind, one shot of files: schema order, lengths, notes and generation."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from bind_bench import PLACEHOLDER_NOTE, Bench, check_record, picture_only, qc_codes, sha_of
from bind_docs import GENERATED, entry_of, folder_claim, ledger_claim, stand_in
from bind_rig import Rig
from dvrkit.manifest import SCHEMA_PATH
from dvrkit.manifest_bind_judge import ShotSpec
from dvrkit.manifest_bind_ledger import LedgerFile
from dvrkit.manifest_bind_shot import (
    GENERATION_KEYS,
    NOTE_LIMIT,
    OWNED,
    PLACEHOLDER_SECONDS,
    SHOT_KEYS,
    STILL_SECONDS,
    Length,
    in_schema_order,
    length_of,
)
from dvrkit.probe import MediaFacts, Rate, VideoFacts
from ledger_docs import ENDPOINT
from manifest_docs import bundled_version, manifest, shot
from probe_docs import healthy_media, healthy_video


def thirty_fps(frames: int) -> VideoFacts:
    """A clip at 30 fps that states its frame count twice alike, so only its rate is out of step."""
    return healthy_video(
        frames=frames,
        frames_claimed=frames,
        r_frame_rate=Rate(30, 1),
        avg_frame_rate=Rate(30, 1),
    )


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    folder = tmp_path / "out"
    folder.mkdir()
    return Bench(folder)


class TestSchemaOrder:
    def test_fields_come_in_the_order_given(self) -> None:
        fields = {"c": 1, "a": 2, "b": 3}

        assert list(in_schema_order(fields, ("a", "b", "c"))) == ["a", "b", "c"]

    def test_fields_the_order_lacks_stay_last_in_their_own_order(self) -> None:
        fields = {"z": 1, "b": 2, "y": 3, "a": 4}

        assert list(in_schema_order(fields, ("a", "b"))) == ["a", "b", "z", "y"]

    def test_the_values_and_the_input_are_untouched(self) -> None:
        fields = {"b": 1, "a": 2}

        assert in_schema_order(fields, ("a", "b")) == {"a": 2, "b": 1}
        assert list(fields) == ["b", "a"]

    def test_the_key_lists_are_the_keys_of_the_schema_in_its_order(self) -> None:
        definitions = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["$defs"]

        assert list(SHOT_KEYS) == list(definitions["shot"]["properties"])
        assert list(GENERATION_KEYS) == list(definitions["generation"]["properties"])

    def test_what_bind_owns_is_a_part_of_the_keys_of_a_shot(self) -> None:
        assert set(SHOT_KEYS) > OWNED


class TestLengthOfAShot:
    @pytest.mark.parametrize(
        ("facts", "seconds"),
        [
            (healthy_media(), 5.042),
            (healthy_media(video=healthy_video(frames=60, r_frame_rate=Rate(30, 1))), 2.0),
            (healthy_media(video=healthy_video(frames=1, r_frame_rate=Rate(24, 1))), 0.042),
            (healthy_media(video=healthy_video(frames=None), duration_s=3.5), 3.5),
            (healthy_media(video=healthy_video(frames=None), duration_s=3.14159), 3.142),
            (
                healthy_media(video=healthy_video(frames=3, r_frame_rate=Rate(1, 1)), duration_s=9),
                3.0,
            ),
            (healthy_media(video=healthy_video(frames=0), duration_s=2.25), 2.25),
            (healthy_media(video=healthy_video(r_frame_rate=None), duration_s=4.0), 4.0),
        ],
    )
    def test_a_clip_that_can_be_measured_sets_the_length(
        self, facts: MediaFacts, seconds: float
    ) -> None:
        assert length_of(facts, "generated") == Length(seconds, True)

    @pytest.mark.parametrize(
        "facts",
        [
            None,
            healthy_media(video=None),
            healthy_media(kind="audio", video=None),
            healthy_media(kind="image"),
            healthy_media(video=healthy_video(frames=None), duration_s=None),
            healthy_media(video=healthy_video(frames=None), duration_s=0.0),
            healthy_media(video=healthy_video(frames=None), duration_s=0.0004),
        ],
    )
    def test_a_clip_that_cannot_be_measured_gets_a_placeholder(
        self, facts: MediaFacts | None
    ) -> None:
        assert length_of(facts, "generated") == Length(PLACEHOLDER_SECONDS, False, PLACEHOLDER_NOTE)

    @pytest.mark.parametrize("facts", [None, healthy_media(kind="image"), healthy_media()])
    def test_a_still_has_the_default_whatever_the_file_is(self, facts: MediaFacts | None) -> None:
        found = length_of(facts, "still")

        assert found == Length(STILL_SECONDS, False, "planned_s is 3 s, the default for a still.")

    def test_a_title_is_a_still_too(self) -> None:
        assert length_of(None, "title").seconds == STILL_SECONDS

    def test_footage_is_measured_like_generated_clips(self) -> None:
        assert length_of(healthy_media(), "footage") == Length(5.042, True)


class TestAShotOfFiles:
    def test_a_clip_becomes_an_ok_shot_with_everything_bind_found(self, bench: Bench) -> None:
        path = bench.clip("s1.mp4")

        built = bench.write(GENERATED, [folder_claim(path)])

        assert built.document == {
            "shot_id": "s1",
            "scene_id": "main",
            "order": 1,
            "origin": "generated",
            "status": "ok",
            "planned_s": 5.042,
            "attempt": 1,
            "file": "clips/s1.mp4",
            "sha256": sha_of(path),
        }
        assert list(built.document) == [key for key in SHOT_KEYS if key in built.document]
        assert (built.shot_id, built.status, built.reason) == ("s1", "ok", None)
        assert built.sha256 == sha_of(path)
        assert bench.passes(built)

    def test_the_order_and_the_scene_are_the_ones_given(self, tmp_path: Path) -> None:
        bench = Bench(tmp_path, scene_id="act-2")
        path = bench.clip("s1.mp4")

        built = bench.write(GENERATED, [folder_claim(path)], order=7)

        assert (built.document["order"], built.document["scene_id"]) == (7, "act-2")

    def test_the_attempt_is_the_one_that_won(self, bench: Bench) -> None:
        early, late = bench.clip("s1_a1.mp4"), bench.clip("s1_a3.mp4")

        built = bench.write(GENERATED, [folder_claim(early, 1), folder_claim(late, 3)])

        assert (built.document["attempt"], built.document["file"]) == (3, "clips/s1_a3.mp4")

    def test_footage_has_no_attempt(self, bench: Bench) -> None:
        path = bench.clip("s1.mov")

        built = bench.write(ShotSpec("s1", "footage"), [folder_claim(path)])

        assert "attempt" not in built.document
        assert built.document["origin"] == "footage"
        assert built.document["planned_s"] == 5.042

    def test_a_file_below_the_media_root_is_named_from_it(self, tmp_path: Path) -> None:
        bench = Bench(tmp_path, media_root=tmp_path / "clips")
        path = bench.clip("s1.mp4")

        assert bench.write(GENERATED, [folder_claim(path)]).document["file"] == "s1.mp4"

    def test_a_file_beside_the_folder_is_named_in_full(self, tmp_path: Path) -> None:
        bench = Bench(tmp_path / "out")
        elsewhere = stand_in(tmp_path / "other", "s1.mp4")

        built = bench.write(GENERATED, [folder_claim(elsewhere)])

        assert built.document["file"] == str(elsewhere.resolve())

    def test_a_clip_the_conform_must_adapt_carries_the_probe_warnings(self, bench: Bench) -> None:
        bench.prober.answer("s1.mp4", healthy_media(video=thirty_fps(frames=60)))

        built = bench.write(GENERATED, [folder_claim(bench.clip("s1.mp4"))])

        assert built.document["planned_s"] == 2.0
        assert qc_codes(built) == ["frame_rate_not_timeline"]
        assert built.status == "ok"

    def test_a_clean_clip_has_no_qc_and_no_note(self, bench: Bench) -> None:
        built = bench.write(GENERATED, [folder_claim(bench.clip("s1.mp4"))])

        assert "qc" not in built.document
        assert "note" not in built.document

    def test_a_still_gets_the_default_length_and_says_so(self, bench: Bench) -> None:
        bench.prober.answer("t1.png", picture_only(kind="image"))
        path = bench.clip("t1.png")

        built = bench.write(ShotSpec("t1", "still"), [folder_claim(path)])

        assert built.status == "ok"
        assert built.document["planned_s"] == 3.0
        assert built.document["note"] == "planned_s is 3 s, the default for a still."
        assert bench.passes(built)


class TestAShotThatIsNotOk:
    def test_a_file_the_probe_fails_is_refused_with_its_file_and_hash(self, bench: Bench) -> None:
        bench.prober.answer("s1.mp4", healthy_media(kind="audio", video=None, video_streams=0))
        path = bench.clip("s1.mp4")

        built = bench.write(GENERATED, [folder_claim(path)])

        reason = "the probe fails the file (no_video): the file holds sound and no picture"
        assert built.status == "refused"
        assert built.reason == reason
        assert built.document["file"] == "clips/s1.mp4"
        assert built.document["sha256"] == sha_of(path)
        assert built.document["qc"] == [
            check_record("no_video", "blocker", "the file holds sound and no picture")
        ]
        assert built.document["note"] == f"{reason[:1].upper()}{reason[1:]}. {PLACEHOLDER_NOTE}"
        assert built.document["planned_s"] == 1.0
        assert bench.passes(built)

    def test_a_file_that_is_listed_but_absent_is_missing_without_a_file(self, bench: Bench) -> None:
        ghost = bench.folder / "clips" / "ghost.mp4"

        built = bench.write(GENERATED, [folder_claim(ghost)])

        assert built.status == "missing"
        assert built.reason == "'ghost.mp4' is listed but not there"
        assert "file" not in built.document
        assert "sha256" not in built.document
        assert built.sha256 is None
        assert built.document["attempt"] == 1
        assert built.document["qc"] == [
            check_record("file_not_found", "blocker", "'ghost.mp4' is listed but not there")
        ]
        assert bench.passes(built)

    @pytest.mark.parametrize(
        ("state", "sentence"),
        [
            ("failed", "The ledger says failed."),
            ("cancelled", "The ledger says cancelled."),
            ("orphaned", "The ledger says orphaned."),
            ("released", "The ledger says released."),
            ("reserved", "The ledger says reserved, not fetched yet."),
            ("pending", "The ledger says pending, not fetched yet."),
            ("completed", "The ledger says completed, not fetched yet."),
        ],
    )
    def test_a_shot_the_ledger_has_not_delivered_is_missing(
        self, bench: Bench, state: str, sentence: str
    ) -> None:
        built = bench.write(GENERATED, entries=[entry_of(state, attempt=2)])

        assert built.status == "missing"
        assert built.document["attempt"] == 2
        assert built.document["note"] == f"{sentence} {PLACEHOLDER_NOTE}"
        assert "qc" not in built.document
        assert bench.passes(built)

    def test_a_shot_the_provider_refused_is_refused_with_the_error_kind_only(
        self, bench: Bench
    ) -> None:
        entry = entry_of("refused", error_kind="content_policy")

        built = bench.write(GENERATED, entries=[entry])

        message = "the provider refused the request, with error kind 'content_policy' in the ledger"
        assert built.status == "refused"
        assert built.reason == message
        assert built.document["qc"] == [check_record("provider_refused", "blocker", message)]
        assert "file" not in built.document
        assert "generation" not in built.document
        assert bench.passes(built)

    def test_a_ledger_that_delivered_a_file_that_is_gone_is_missing(self, bench: Bench) -> None:
        ghost = bench.folder / "gone.mp4"
        entry = entry_of("verified", files=[LedgerFile(ghost, None)])

        built = bench.write(GENERATED, [ledger_claim(ghost, entry)], [entry])

        assert built.status == "missing"
        assert qc_codes(built) == ["file_not_found"]
        assert "generation" not in built.document


class TestPassedOverAttempts:
    def test_a_later_failed_attempt_is_named_and_the_earlier_file_counts(
        self, bench: Bench
    ) -> None:
        path = bench.clip("s1_a1.mp4")
        failed = entry_of("failed", attempt=2, index=1)

        built = bench.write(GENERATED, [folder_claim(path, 1)], [failed])

        assert built.status == "ok"
        assert built.document["attempt"] == 1
        assert built.document["note"] == "Attempt 2 was passed over: the ledger says failed."
        assert built.reason is None

    def test_the_sentences_come_newest_attempt_first(self, bench: Bench) -> None:
        path = bench.clip("s1_a1.mp4")
        entries = [
            entry_of("failed", attempt=2, index=1),
            entry_of("cancelled", attempt=3, index=2),
        ]

        built = bench.write(GENERATED, [folder_claim(path, 1)], entries)

        assert built.document["note"] == (
            "Attempt 3 was passed over: the ledger says cancelled. "
            "Attempt 2 was passed over: the ledger says failed."
        )

    def test_a_long_history_is_cut_to_the_limit(self, bench: Bench) -> None:
        path = bench.clip("s1_a1.mp4")
        entries = [entry_of("failed", attempt=n, index=n) for n in range(2, 62)]

        built = bench.write(GENERATED, [folder_claim(path, 1)], entries)

        note = str(built.document["note"])
        assert len(note) == NOTE_LIMIT == 800
        assert note.endswith("…")
        assert note.startswith("Attempt 61 was passed over: the ledger says failed. Attempt 60")

    def test_the_note_of_the_plan_is_not_cut(self, bench: Bench) -> None:
        path = bench.clip("s1_a1.mp4")
        entries = [entry_of("failed", attempt=n, index=n) for n in range(2, 62)]
        wise = "Keep the fog. " * 100
        planned = shot("s1", 1, planned_s=5, note=wise)

        built = bench.write_plan(planned, [folder_claim(path, 1)], entries)

        note = str(built.document["note"])
        assert note.startswith(wise)
        assert len(note) == len(wise) + 1 + NOTE_LIMIT


class TestGeneration:
    def test_the_entry_that_made_the_file_names_the_request(self, bench: Bench) -> None:
        path = bench.clip("s1.mp4")
        entry = entry_of("verified", files=[LedgerFile(path, None)])

        built = bench.write(GENERATED, [ledger_claim(path, entry)], [entry])

        assert built.document["generation"] == {
            "provider": "fal",
            "model": ENDPOINT,
            "request_id": "req-0",
            "ledger_tool_use_id": "toolu_0",
        }
        assert list(built.document["generation"]) == [
            "provider",
            "model",
            "request_id",
            "ledger_tool_use_id",
        ]
        assert bench.passes(built)

    def test_an_entry_without_a_request_id_leaves_it_out(self, bench: Bench) -> None:
        path = bench.clip("s1.mp4")
        entry = replace(entry_of("verified", files=[LedgerFile(path, None)]), request_id=None)

        built = bench.write(GENERATED, [ledger_claim(path, entry)], [entry])

        assert built.document["generation"] == {
            "provider": "fal",
            "model": ENDPOINT,
            "ledger_tool_use_id": "toolu_0",
        }

    def test_a_file_of_the_folder_takes_its_request_from_the_delivered_entry(
        self, bench: Bench
    ) -> None:
        path = bench.clip("s1.mp4")
        entry = entry_of("fetched", index=3)

        built = bench.write(GENERATED, [folder_claim(path)], [entry])

        assert built.document["generation"]["ledger_tool_use_id"] == "toolu_3"  # type: ignore[index]

    def test_a_file_with_no_entry_has_no_generation(self, bench: Bench) -> None:
        built = bench.write(GENERATED, [folder_claim(bench.clip("s1.mp4"))])

        assert "generation" not in built.document

    def test_the_prompt_and_seed_of_the_plan_stay_beside_what_the_ledger_knows(
        self, bench: Bench
    ) -> None:
        path = bench.clip("s1.mp4")
        entry = entry_of("verified", files=[LedgerFile(path, None)])
        planned = shot(
            "s1",
            1,
            planned_s=5,
            generation={
                "model": "planned/model",
                "seed": 7,
                "prompt": "A fox at dawn",
                "reference_ids": ["a1"],
            },
        )

        built = bench.write_plan(planned, [ledger_claim(path, entry)], [entry])

        assert built.document["generation"] == {
            "provider": "fal",
            "model": ENDPOINT,
            "seed": 7,
            "prompt": "A fox at dawn",
            "reference_ids": ["a1"],
            "request_id": "req-0",
            "ledger_tool_use_id": "toolu_0",
        }
        assert list(built.document["generation"]) == list(GENERATION_KEYS)
        assert planned["generation"]["model"] == "planned/model"  # type: ignore[index]

    def test_a_plan_with_a_generation_keeps_it_when_the_ledger_knows_nothing(
        self, bench: Bench
    ) -> None:
        planned = shot("s1", 1, planned_s=5, generation={"prompt": "A fox", "seed": "s-1"})

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert built.document["generation"] == {"seed": "s-1", "prompt": "A fox"}


class TestTheKeyAndTheSongSync:
    def test_a_plan_keeps_its_key_and_song_sync_in_the_schema_order(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=5, song_sync=True, key="turn", criticality="must")

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert (built.document["key"], built.document["song_sync"]) == ("turn", True)
        assert list(built.document) == [key for key in SHOT_KEYS if key in built.document]
        assert bench.passes(built)

    def test_what_a_reframe_keeps_in_frame_stays_last(self, bench: Bench) -> None:
        planned = shot("s1", 1, planned_s=5, keep_in_frame=["product"], note="the packshot")

        built = bench.write_plan(planned, [folder_claim(bench.clip("s1.mp4"))])

        assert list(built.document)[-2:] == ["note", "keep_in_frame"]
        assert built.document["keep_in_frame"] == ["product"]
        assert bench.passes(built)

    def test_a_skeleton_of_1_1_binds_and_is_written_at_the_bundled_version(
        self, tmp_path: Path
    ) -> None:
        rig = Rig(tmp_path)
        rig.add("s1.mp4")
        skeleton = manifest([shot("s1", 1, planned_s=5), shot("s2", 2)], width=1920, height=1080)
        skeleton["contract_version"] = "1.1.0"

        rig.bind(skeleton=skeleton)

        assert rig.manifest()["contract_version"] == bundled_version() != "1.1.0"
        assert [each["status"] for each in rig.shots().values()] == ["ok", "planned"]
        assert rig.check_written() == []
