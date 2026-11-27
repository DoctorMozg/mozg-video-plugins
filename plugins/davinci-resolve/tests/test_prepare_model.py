"""The values of a dvr-prepare plan: what they refuse, what they answer and how they print."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit.manifest_checks import Finding
from dvrkit.prepare_model import (
    AUDIO_REWRITE,
    PATH_LIMIT,
    PREPARE_VERSION,
    REPORT_NAME,
    SILENCE_ADD,
    TOOL,
    VIDEO_COPY,
    VIDEO_TRANSCODE,
    Action,
    Conflict,
    ConflictProblem,
    DiskCheck,
    Duck,
    ManifestRef,
    PlanItem,
    Recipe,
    Skipped,
    Source,
    fingerprint_of,
    is_safe_key,
    item_fingerprint,
    require_member,
    shown,
)
from dvrkit.probe import Rate
from dvrkit.probe_rules import QcFinding
from dvrkit.sizes import GIB
from prepare_docs import (
    OUT,
    RATE,
    SAMPLES,
    copy_recipe,
    item,
    plan_of,
    prores_recipe,
    refused_item,
    unchanged_item,
    wav_recipe,
)

DUCK = Duck(((12, 24), (30, 36)), 6, 24)


class TestVocabulary:
    def test_the_names_that_reach_the_disk_and_the_report_are_these(self) -> None:
        assert (REPORT_NAME, TOOL, PREPARE_VERSION) == ("prepare_report.json", "dvr-prepare", 1)

    def test_the_codes_of_the_actions_are_these(self) -> None:
        assert (AUDIO_REWRITE, SILENCE_ADD, VIDEO_COPY, VIDEO_TRANSCODE) == (
            "audio_rewrite",
            "silence_add",
            "video_copy",
            "video_transcode",
        )


class TestShown:
    def test_a_path_is_quoted_on_one_line(self) -> None:
        assert shown(Path("/clips/a b.mp4")) == "'/clips/a b.mp4'"
        assert shown("a\nb\x1b[31m") == "'a\\nb\\x1b[31m'"

    def test_a_long_path_is_cut_to_the_limit(self) -> None:
        found = shown("/clips/" + "x" * 500)

        assert len(found) == PATH_LIMIT == 200
        assert found.endswith("\u2026")


class TestRequireMember:
    @pytest.mark.parametrize("value", ["", "Add", None, 7, ["add"]], ids=repr)
    def test_what_is_not_one_of_the_allowed_texts_is_refused_with_the_list_and_the_value(
        self, value: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^mode must be one of add, leave, got "):
            require_member(value, ("add", "leave"), "mode")

    def test_one_of_the_allowed_texts_passes(self) -> None:
        require_member("leave", ("add", "leave"), "mode")


class TestSafeKeys:
    @pytest.mark.parametrize(
        "key", ["s1", "S_1", "a.b-c_d", "0", "shot.final.v2", "A" * 128], ids=repr
    )
    def test_the_characters_of_a_manifest_id_make_a_safe_key(self, key: str) -> None:
        assert is_safe_key(key)

    @pytest.mark.parametrize(
        "key",
        [
            "",
            ".hidden",
            "-x",
            "_x",
            "a b",
            "clip é",
            "a/b",
            "a\\b",
            "x\n",
            "A" * 129,
            "..",
            None,
            5,
        ],
        ids=repr,
    )
    def test_anything_else_is_not(self, key: object) -> None:
        assert not is_safe_key(key)


class TestSource:
    def test_a_source_is_an_absolute_path_with_what_was_read_of_it(self) -> None:
        found = Source(Path("/clips/a.mp4"), size=5, sha256="b" * 64)

        assert found.as_dict() == {"path": "/clips/a.mp4", "size": 5, "sha256": "b" * 64}

    def test_what_was_not_read_is_none(self) -> None:
        assert Source(Path("/clips/a.mp4")).as_dict() == {
            "path": "/clips/a.mp4",
            "size": None,
            "sha256": None,
        }

    @pytest.mark.parametrize("path", [Path("a.mp4"), "/clips/a.mp4"], ids=repr)
    def test_a_path_that_is_not_absolute_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match="a source path must be absolute"):
            Source(path)  # type: ignore[arg-type]


class TestManifestRef:
    def test_it_names_the_manifest_by_place_and_content(self) -> None:
        ref = ManifestRef(Path("/m/manifest.json"), "c" * 64)

        assert ref.as_dict() == {"path": "/m/manifest.json", "sha256": "c" * 64}

    @pytest.mark.parametrize("path", [Path("manifest.json"), "/m/manifest.json"], ids=repr)
    def test_a_path_that_is_not_an_absolute_path_is_refused(self, path: object) -> None:
        with pytest.raises(ValueError, match="a manifest path must be absolute"):
            ManifestRef(path, "c" * 64)  # type: ignore[arg-type]

    def test_an_empty_hash_is_refused(self) -> None:
        with pytest.raises(ValueError, match="sha256 must be a non-empty text"):
            ManifestRef(Path("/m/manifest.json"), " ")


class TestAction:
    def test_it_lists_its_reasons(self) -> None:
        found = Action("audio_rewrite", ("aac_audio", "audio_rate"), "aac -> pcm")

        assert found.as_dict() == {
            "code": "audio_rewrite",
            "reasons": ["aac_audio", "audio_rate"],
            "detail": "aac -> pcm",
        }

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"code": " "}, "code must be a non-empty text"),
            ({"detail": ""}, "detail must be a non-empty text"),
            ({"reasons": ()}, "an action needs reasons as non-empty texts"),
            ({"reasons": ("",)}, "an action needs reasons as non-empty texts"),
            ({"reasons": (5,)}, "an action needs reasons as non-empty texts"),
        ],
    )
    def test_an_action_without_a_code_a_detail_or_reasons_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        base = Action("video_copy", ("mov_container",), "copied")

        with pytest.raises(ValueError, match=message):
            replace(base, **changes)


class TestRecipe:
    def test_a_copy_beside_written_sound_reads_back_as_plain_values(self) -> None:
        assert copy_recipe(hevc_tag=True).as_dict() == {
            "container": "mov",
            "video": "copy",
            "fps": None,
            "hevc_tag": True,
            "audio": "pcm",
            "audio_rate": RATE,
            "audio_channels": 2,
            "audio_samples": SAMPLES,
        }

    def test_a_transcode_names_its_frame_rate_as_a_fraction(self) -> None:
        found = prores_recipe(fps=Rate(30000, 1001)).as_dict()

        assert (found["video"], found["fps"], found["audio"]) == ("prores", "30000/1001", "keep")

    def test_a_transcode_knows_its_frame_rate(self) -> None:
        assert prores_recipe(fps=Rate(25, 1)).frame_rate == Rate(25, 1)

    def test_a_copy_has_no_frame_rate_of_its_own(self) -> None:
        recipe = copy_recipe()

        with pytest.raises(ValueError, match="only an encoded picture has a frame rate"):
            _ = recipe.frame_rate

    def test_a_sound_file_has_no_picture_and_prints_its_own_container_rate_and_channels(
        self,
    ) -> None:
        assert wav_recipe(audio_rate=44100, audio_channels=1).as_dict() == {
            "container": "wav",
            "video": None,
            "fps": None,
            "hevc_tag": False,
            "audio": "pcm",
            "audio_rate": 44100,
            "audio_channels": 1,
            "audio_samples": None,
        }

    @pytest.mark.parametrize(
        ("recipe", "message"),
        [
            (lambda: wav_recipe(video="copy"), "a wav recipe has no picture"),
            (lambda: wav_recipe(fps=Rate(24, 1)), "a wav recipe has no picture"),
            (lambda: wav_recipe(hevc_tag=True), "a wav recipe has no picture"),
            (lambda: wav_recipe(audio="keep"), "converts a sound file to pcm"),
            (lambda: wav_recipe(audio_samples=10), "converts a sound file to pcm"),
            (lambda: copy_recipe(video=None), "a mov recipe needs a video mode"),
            (lambda: copy_recipe(video="gif"), "video must be one of copy, prores"),
            (lambda: copy_recipe(fps=Rate(24, 1)), "an encoded picture needs fps"),
            (lambda: prores_recipe(fps=None), "an encoded picture needs fps"),
            (lambda: prores_recipe(hevc_tag=True), "the hvc1 tag belongs to a copied picture"),
            (lambda: copy_recipe(container="mp4"), "container must be one of mov, wav"),
            (lambda: copy_recipe(audio="mix"), "audio must be one of keep, pcm, silence, none"),
            (lambda: copy_recipe(audio_rate=0), "audio_rate must be a whole number, 1 or more"),
            (lambda: copy_recipe(audio_channels=-1), "audio_channels must be a whole number"),
            (lambda: copy_recipe(audio_channels=3), "written sound has 1 or 2 channels, got 3"),
            (lambda: copy_recipe(audio_channels=6), "written sound has 1 or 2 channels, got 6"),
            (lambda: copy_recipe(audio_channels=0), "written sound has 1 or 2 channels, got 0"),
            (lambda: copy_recipe(audio_samples=None), "audio_samples must be a whole number"),
            (lambda: copy_recipe(audio_samples=0), "audio_samples must be a whole number"),
            (lambda: prores_recipe(audio_samples=5), "keeps or leaves out the sound"),
            (lambda: prores_recipe(audio="none", audio_samples=5), "keeps or leaves out"),
            (
                lambda: copy_recipe(audio="silence", audio_channels=1),
                "synthetic silence is stereo",
            ),
        ],
    )
    def test_a_recipe_that_contradicts_itself_is_refused(
        self, recipe: Callable[[], Recipe], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            recipe()

    @pytest.mark.parametrize("channels", [1, 2])
    def test_written_sound_is_mono_or_stereo(self, channels: int) -> None:
        assert copy_recipe(audio_channels=channels).audio_channels == channels

    @pytest.mark.parametrize("audio", ["keep", "none"])
    def test_sound_that_is_kept_or_left_out_may_have_any_channel_count(self, audio: str) -> None:
        found = prores_recipe(audio=audio, audio_channels=6)

        assert found.audio_channels == 6


class TestDuck:
    def test_a_bed_prints_its_windows_and_how_it_dips(self) -> None:
        found = wav_recipe(duck=DUCK).as_dict()["duck"]

        assert found == {
            "windows": [[12, 24], [30, 36]],
            "start_frame": 6,
            "fps": 24,
            "depth_db": 8.0,
            "attack_s": 0.15,
            "release_s": 0.35,
        }

    @pytest.mark.parametrize(
        ("start_frame", "seconds"),
        [(6, ((0.25, 0.75), (1.0, 1.25))), (30, ((-0.75, -0.25), (0.0, 0.25)))],
    )
    def test_its_windows_count_in_seconds_of_the_stem_file(
        self, start_frame: int, seconds: tuple[tuple[float, float], ...]
    ) -> None:
        assert replace(DUCK, start_frame=start_frame).seconds() == seconds

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"windows": ()}, "one window at least"),
            ({"windows": [(12, 24)]}, "one window at least"),
            ({"windows": ((24, 12),)}, "runs forward"),
            ({"windows": ((-1, 12),)}, "runs forward"),
            ({"windows": ((1.0, 12),)}, "runs forward"),
            ({"windows": ((True, 12),)}, "runs forward"),
            ({"windows": ((1, 2, 3),)}, "runs forward"),
            ({"windows": ((30, 36), (12, 24))}, "in time order"),
            ({"start_frame": -1}, "start_frame must be a whole number"),
            ({"fps": 0}, "fps must be a whole number, 1 or more"),
            ({"depth_db": 0.0}, "depth_db must be a positive number"),
            ({"attack_s": float("nan")}, "attack_s must be a positive number"),
            ({"release_s": -0.35}, "release_s must be a positive number"),
        ],
    )
    def test_a_dip_that_cannot_be_baked_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            replace(DUCK, **changes)

    def test_only_a_sound_file_is_baked_with_dips(self) -> None:
        with pytest.raises(ValueError, match="only a wav recipe bakes a bed"):
            copy_recipe(duck=DUCK)


class TestPlanItem:
    def test_an_item_to_prepare_prints_its_whole_decision(self) -> None:
        found = item().as_dict()

        assert found["key"] == "s1"
        assert found["kind"] == "shot"
        assert found["outcome"] == "prepare"
        assert found["target"] == "/out/s1.mov"
        assert found["estimated_bytes"] == 1000
        assert found["shares"] is None
        assert found["source"] == {"path": "/clips/s1.mp4", "size": 1000, "sha256": "a" * 64}
        assert found["actions"] == [
            {"code": "video_copy", "reasons": ["mov_container"], "detail": "h264 copied"}
        ]
        assert found["recipe"] == copy_recipe().as_dict()
        assert isinstance(found["facts"], dict)
        assert found["findings"] == []

    def test_an_item_prints_the_file_it_shares_and_its_findings(self) -> None:
        warning = QcFinding("warn", "size_odd", "1281x720 has an odd width")

        found = item(shares="s0", findings=(warning,)).as_dict()

        assert found["shares"] == "s0"
        assert found["findings"] == [
            {"level": "warn", "code": "size_odd", "message": "1281x720 has an odd width"}
        ]

    def test_an_item_that_writes_nothing_prints_no_recipe_target_or_facts_it_lacks(self) -> None:
        found = refused_item().as_dict()

        assert (found["recipe"], found["target"], found["facts"]) == (None, None, None)
        assert found["reason_code"] == "video_codec"
        assert found["reason"] == "the picture is 'vp9', which a MOV file cannot hold"

    def test_the_fingerprint_keeps_what_a_saved_plan_must_still_match(self) -> None:
        found = item().fingerprint()

        assert sorted(found) == [
            "actions",
            "key",
            "kind",
            "outcome",
            "reason_code",
            "recipe",
            "shares",
            "source",
            "target",
        ]
        assert found["actions"] == [{"code": "video_copy", "reasons": ["mov_container"]}]

    @pytest.mark.parametrize(
        ("found", "expected"),
        [
            (
                item(shares="s0"),
                {
                    "key": "s1",
                    "kind": "shot",
                    "source": {"path": "/clips/s1.mp4", "size": 1000, "sha256": "a" * 64},
                    "outcome": "prepare",
                    "actions": [{"code": "video_copy", "reasons": ["mov_container"]}],
                    "recipe": copy_recipe().as_dict(),
                    "target": "/out/s1.mov",
                    "shares": "s0",
                    "reason_code": None,
                },
            ),
            (
                refused_item(),
                {
                    "key": "s3",
                    "kind": "shot",
                    "source": {"path": "/clips/s3.webm", "size": 1000, "sha256": "a" * 64},
                    "outcome": "refused",
                    "actions": [],
                    "recipe": None,
                    "target": None,
                    "shares": None,
                    "reason_code": "video_codec",
                },
            ),
        ],
        ids=["sharing", "refused"],
    )
    def test_the_fingerprint_holds_each_of_these_values(
        self, found: PlanItem, expected: dict[str, object]
    ) -> None:
        assert found.fingerprint() == expected

    def test_the_fingerprint_leaves_out_what_the_probe_or_the_estimate_can_change(self) -> None:
        loud = item(estimated_bytes=5, reason="x" * 3, facts=None)

        assert loud.fingerprint() == item().fingerprint()

    def test_an_item_writes_a_file_unless_it_shares_one(self) -> None:
        assert item().writes
        assert not item(shares="s0", estimated_bytes=0).writes

    @pytest.mark.parametrize("make", [unchanged_item, refused_item])
    def test_an_item_that_is_left_alone_or_refused_writes_nothing(
        self, make: Callable[[], PlanItem]
    ) -> None:
        assert not make().writes

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"key": " "}, "key must be a non-empty text"),
            ({"kind": "clip"}, "kind must be one of shot, stem, file"),
            ({"outcome": "skip"}, "outcome must be one of prepare, unchanged, refused"),
            ({"estimated_bytes": -1}, "estimated_bytes must be a whole number"),
            ({"recipe": None}, "is to be prepared and needs a recipe and a target"),
            ({"target": None}, "is to be prepared and needs a recipe and a target"),
        ],
    )
    def test_an_item_to_prepare_is_checked(self, changes: dict[str, Any], message: str) -> None:
        with pytest.raises(ValueError, match=message):
            item(**changes)

    @pytest.mark.parametrize(
        "changes",
        [{"target": OUT / "x.mov"}, {"recipe": copy_recipe()}],
        ids=["a target", "a recipe"],
    )
    def test_an_item_that_is_left_alone_has_no_target_or_recipe(
        self, changes: dict[str, Any]
    ) -> None:
        with pytest.raises(ValueError, match="writes nothing, so it has no recipe or target"):
            unchanged_item(**changes)

    def test_a_refusal_needs_its_reason(self) -> None:
        with pytest.raises(ValueError, match="is refused and needs a reason"):
            refused_item(reason=None)

    def test_only_an_item_to_prepare_can_share_a_file(self) -> None:
        with pytest.raises(ValueError, match="shares a file but writes none"):
            unchanged_item(shares="s1")


class TestSkippedDiskAndConflicts:
    def test_a_skipped_entry_says_why(self) -> None:
        assert Skipped("s9", "status 'missing' has no file").as_dict() == {
            "key": "s9",
            "reason": "status 'missing' has no file",
        }

    def test_a_skipped_entry_without_a_reason_is_refused(self) -> None:
        with pytest.raises(ValueError, match="reason must be a non-empty text"):
            Skipped("s9", "")

    @pytest.mark.parametrize(
        ("free", "needed", "keep", "ok"),
        [
            (10 * GIB, 7 * GIB, 2 * GIB, True),
            (9 * GIB, 7 * GIB, 2 * GIB, True),
            (9 * GIB - 1, 7 * GIB, 2 * GIB, False),
            (0, 1, 0, False),
            (1, 1, 0, True),
            (None, 1, 0, False),
            (None, 0, 2 * GIB, True),
            (0, 0, 2 * GIB, True),
        ],
    )
    def test_the_room_must_cover_the_bytes_and_leave_the_minimum_free(
        self, free: int | None, needed: int, keep: int, ok: bool
    ) -> None:
        check = DiskCheck(free, needed, keep)

        assert check.ok is ok
        assert check.as_dict() == {
            "free_bytes": free,
            "needed_bytes": needed,
            "min_free_bytes": keep,
            "ok": ok,
        }

    @pytest.mark.parametrize(
        ("problem", "words"),
        [
            ("target_exists", "already exists; dvr-prepare never overwrites a file"),
            ("report_exists", "already exists; dvr-prepare never overwrites a file"),
            (
                "part_leftover",
                "left over from an interrupted run; remove it by hand, "
                "dvr-prepare deletes only files it has just made",
            ),
        ],
    )
    def test_a_conflict_names_the_path_and_the_way_out(
        self, problem: ConflictProblem, words: str
    ) -> None:
        found = Conflict(OUT / "s1.mov", problem, "s1")

        assert found.message.startswith("'/out/s1.mov' ")
        assert words in found.message
        assert found.as_dict() == {
            "path": "/out/s1.mov",
            "problem": problem,
            "key": "s1",
            "message": found.message,
        }


class TestPlan:
    def test_a_plan_of_prepared_unchanged_and_refused_items_counts_them(self) -> None:
        plan = plan_of(item("a"), item("b"), unchanged_item(), refused_item())
        plan = replace(plan, skipped=(Skipped("m", "missing"),))

        assert plan.counts() == {"prepare": 2, "unchanged": 1, "refused": 1, "skipped": 1}

    def test_a_plan_without_trouble_is_ok_and_startable(self) -> None:
        plan = plan_of(item(), unchanged_item())

        assert (plan.startable, plan.ok, plan.manifest_failed) == (True, True, False)

    def test_a_refused_item_does_not_stop_a_run_but_makes_the_plan_not_ok(self) -> None:
        plan = plan_of(item(), refused_item())

        assert (plan.startable, plan.ok) == (True, False)
        assert [found.key for found in plan.refused] == ["s3"]

    @pytest.mark.parametrize(
        "changes",
        [
            {"conflicts": (Conflict(OUT / "s1.mov", "target_exists", "s1"),)},
            {"disk": DiskCheck(10, 1000, 0)},
            {"manifest_findings": (Finding("fail", "schema.required", "", "a field is missing"),)},
        ],
        ids=["a conflict", "too little room", "a failed manifest"],
    )
    def test_a_plan_with_a_conflict_a_full_disk_or_a_failed_manifest_cannot_start(
        self, changes: dict[str, Any]
    ) -> None:
        plan = plan_of(item(), **changes)

        assert (plan.startable, plan.ok) == (False, False)

    def test_a_warning_of_the_manifest_does_not_stop_a_run(self) -> None:
        plan = plan_of(item(), manifest_findings=(Finding("warn", "note", "", "check it"),))

        assert (plan.manifest_failed, plan.ok) == (False, True)

    def test_the_plan_prints_every_part_of_itself(self) -> None:
        manifest = ManifestRef(Path("/m/manifest.json"), "d" * 64)
        finding = Finding("warn", "note", "/shots/0", "check it")
        plan = plan_of(
            item(),
            skipped=(Skipped("m", "missing"),),
            manifest=manifest,
            manifest_findings=(finding,),
            conflicts=(Conflict(OUT / "s1.mov", "target_exists", "s1"),),
        )

        found = plan.as_dict()

        assert found["tool"] == "dvr-prepare"
        assert found["prepare_version"] == 1
        assert found["mode"] == "plan"
        assert found["created_at"] == "2026-10-19T12:00:00Z"
        assert found["ok"] is False
        assert found["out"] == "/out"
        assert found["silence"] == "add"
        assert found["audio_rate"] == RATE
        assert found["manifest"] == {"path": "/m/manifest.json", "sha256": "d" * 64}
        assert found["manifest_findings"] == [
            {"level": "warn", "code": "note", "path": "/shots/0", "message": "check it"}
        ]
        assert found["counts"] == {"prepare": 1, "unchanged": 0, "refused": 0, "skipped": 1}
        assert found["skipped"] == [{"key": "m", "reason": "missing"}]
        assert found["disk"] == plan.disk.as_dict()
        assert found["conflicts"] == [plan.conflicts[0].as_dict()]
        assert found["items"] == [item().as_dict()]

    def test_a_plan_prints_the_silence_and_the_rate_it_was_made_for(self) -> None:
        plan = plan_of(item(), silence="leave", audio_rate=44100)

        found = plan.as_dict()

        assert (found["silence"], found["audio_rate"]) == ("leave", 44100)
        assert (plan.fingerprint()["silence"], plan.fingerprint()["audio_rate"]) == ("leave", 44100)

    def test_a_plan_without_a_manifest_prints_none(self) -> None:
        assert plan_of(item()).as_dict()["manifest"] is None

    def test_the_fingerprint_holds_the_files_and_the_decisions_but_not_the_clock_or_the_disk(
        self,
    ) -> None:
        plan = plan_of(item(), skipped=(Skipped("m", "missing"),))

        later = replace(plan, created_at="2030-01-01T00:00:00Z", disk=DiskCheck(1, 1, 1))

        assert plan.fingerprint() == later.fingerprint()
        assert plan.fingerprint() == {
            "out": "/out",
            "silence": "add",
            "audio_rate": RATE,
            "manifest": None,
            "items": [item().fingerprint()],
            "skipped": [{"key": "m", "reason": "missing"}],
        }

    def test_the_fingerprint_names_the_manifest_it_was_made_from(self) -> None:
        manifest = ManifestRef(Path("/m/manifest.json"), "d" * 64)

        found = plan_of(item(), manifest=manifest).fingerprint()

        assert found["manifest"] == manifest.as_dict()

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"out": Path("out")}, "the target folder must be an absolute path"),
            ({"out": "/out"}, "the target folder must be an absolute path"),
            ({"silence": "mute"}, "silence must be one of add, leave"),
            ({"audio_rate": 0}, "audio_rate must be a whole number, 1 or more"),
        ],
    )
    def test_a_plan_with_a_bad_folder_silence_policy_or_rate_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            plan_of(item(), **changes)


class TestFingerprintOfAPrintedPlan:
    def test_a_plan_read_back_from_its_json_has_the_fingerprint_it_had(self) -> None:
        plan = plan_of(item("s1"), unchanged_item("s2"), refused_item("s3"))

        printed = json.loads(json.dumps(plan.as_dict()))

        assert fingerprint_of(printed) == plan.fingerprint()

    def test_an_item_read_back_from_its_json_has_the_fingerprint_it_had(self) -> None:
        printed = json.loads(json.dumps(item().as_dict()))

        assert item_fingerprint(printed) == item().fingerprint()

    def test_what_a_hand_edited_plan_lacks_reads_as_none_and_what_is_odd_stays_as_it_is(
        self,
    ) -> None:
        found = fingerprint_of({"items": [{"key": "s1", "actions": [7]}, "odd"], "silence": "add"})

        assert found["items"] == [
            {
                "key": "s1",
                "kind": None,
                "source": None,
                "outcome": None,
                "actions": [7],
                "recipe": None,
                "target": None,
                "shares": None,
                "reason_code": None,
            },
            "odd",
        ]
        assert (found["silence"], found["out"], found["skipped"]) == ("add", None, None)

    def test_items_that_are_no_list_are_kept_as_they_are(self) -> None:
        assert fingerprint_of({"items": "none"})["items"] == "none"
