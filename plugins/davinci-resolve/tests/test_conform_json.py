"""A conform plan is written as strict JSON and read back only when it is exactly a plan."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any

import pytest
from conform_model_docs import (
    HASH,
    OTHER_HASH,
    SECOND_TAKE,
    bed_stem,
    caption,
    dissolving,
    edited,
    empty_plan,
    finding,
    gap_segment,
    insert_placement,
    insert_plan,
    make_plan,
    manifest_ref,
    marker,
    picture_file,
    plan_document,
    prepared_ref,
    project,
    shot_segment,
    sound_file,
    text_of,
    without,
)
from dvrkit.conform_model import ConformPlan, PlanFormatError, PlanVersionError
from dvrkit.errors import ResolveError

# A picture with stereo sound and a mono stem.
CHANNELS = make_plan(media=(picture_file(audio_channels=2), sound_file(audio_channels=1)))
# A plan whose one placed shot keeps its own sound switched off.
MUTED = make_plan(
    project=project(take_sound="none"), segments=(shot_segment(muted=True), gap_segment())
)
TOP_KEYS = [
    "conform_plan_version",
    "created_at",
    "manifest",
    "prepared",
    "project",
    "settings",
    "media",
    "segments",
    "inserts",
    "skipped",
    "audio_tracks",
    "stems",
    "captions",
    "markers",
    "findings",
    "blocked",
    "totals",
]


class TestJsonWriting:
    def test_the_keys_come_in_the_documented_order(self) -> None:
        assert list(make_plan().as_dict()) == TOP_KEYS

    def test_the_text_ends_with_one_newline_and_is_indented_by_two(self) -> None:
        text = make_plan().to_json()
        assert text.endswith("}\n")
        assert text.splitlines()[1] == '  "conform_plan_version": 2,'

    def test_the_text_is_the_document_of_the_plan(self) -> None:
        plan = make_plan()
        assert json.loads(plan.to_json()) == plan.as_dict()

    def test_the_derived_keys_are_written(self) -> None:
        document = json.loads(make_plan(findings=(finding("fail"),)).to_json())
        assert document["blocked"] is True
        assert document["totals"] == {
            "frames": 192,
            "seconds": 8.0,
            "placed": 1,
            "gaps": 1,
            "skipped": 1,
            "inserts": 0,
            "inserts_skipped": 0,
        }
        assert document["settings"][3] == ["timelineFrameRate", "24"]

    def test_a_missing_prepare_report_is_written_as_null(self) -> None:
        assert empty_plan().as_dict()["prepared"] is None

    def test_a_whole_gain_is_written_as_a_float(self) -> None:
        assert '"gain_db": -14.0' in make_plan().to_json()

    def test_text_in_other_scripts_is_written_as_it_is(self) -> None:
        plan = make_plan(captions=(caption(text="Привет, мир"),))
        assert "Привет, мир" in plan.to_json()

    def test_text_that_cannot_be_utf8_is_written_with_escapes_and_stays_whole(self) -> None:
        plan = make_plan(markers=(marker(note="a\ud800b"),))
        text = plan.to_json()
        assert text.encode("utf-8")
        assert text.startswith('{\n  "conform_plan_version": 2,\n  "created_at": ')
        assert ConformPlan.from_json(text) == plan


class TestJsonReading:
    @pytest.mark.parametrize(
        "plan",
        [
            make_plan(),
            empty_plan(),
            make_plan(prepared=None, findings=()),
            make_plan(captions=(caption(text='Привет "мир"\n- два'),)),
            make_plan(project=project(name=None)),
            make_plan(
                markers=(marker(note=""),), stems=(bed_stem(gain_db=None, duck_priority=None),)
            ),
            CHANNELS,
        ],
        ids=["full", "empty", "no report", "unicode", "no name", "empty note", "channels"],
    )
    def test_a_round_trip_is_lossless(self, plan: ConformPlan) -> None:
        again = ConformPlan.from_json(plan.to_json())
        assert again == plan
        assert again.to_json() == plan.to_json()

    @pytest.mark.parametrize("value", [None, 5, b"{}", ["{}"]])
    def test_the_input_must_be_text(self, value: object) -> None:
        with pytest.raises(ValueError, match="text must be a str"):
            ConformPlan.from_json(value)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "text", ["", "{", "not json", '{"a": 1,}', '{"a": 1, "a": 2}', '{"a": NaN}', '{"a": 1e999}']
    )
    def test_text_that_is_not_json_is_refused(self, text: str) -> None:
        with pytest.raises(PlanFormatError, match="the plan is not valid JSON"):
            ConformPlan.from_json(text)

    @pytest.mark.parametrize("text", ["[]", "3", "null", '"plan"', "true"])
    def test_the_plan_must_be_an_object(self, text: str) -> None:
        with pytest.raises(PlanFormatError, match="the plan must be a JSON object"):
            ConformPlan.from_json(text)

    @pytest.mark.parametrize("key", TOP_KEYS)
    def test_every_top_level_key_is_required(self, key: str) -> None:
        document = without(plan_document(), f"/{key}")
        with pytest.raises(PlanFormatError, match=f"the plan lacks '{key}'"):
            ConformPlan.from_json(text_of(document))

    def test_an_unknown_top_level_key_is_refused(self) -> None:
        document = plan_document(extra=1)
        with pytest.raises(PlanFormatError, match="the plan has unknown 'extra'"):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize("version", [3, 0, -1, 10**30])
    def test_a_plan_of_another_version_is_told_apart(self, version: int) -> None:
        with pytest.raises(
            PlanVersionError, match=f"the plan is version {version}, .*reads versions 1 and 2"
        ):
            ConformPlan.from_json(text_of(plan_document(conform_plan_version=version)))

    def test_another_version_is_told_before_its_other_keys_are_judged(self) -> None:
        text = '{"conform_plan_version": 3, "shots": []}'
        with pytest.raises(PlanVersionError):
            ConformPlan.from_json(text)

    @pytest.mark.parametrize("version", ["2", 2.0, True, None, [2]])
    def test_the_version_must_be_a_whole_number(self, version: object) -> None:
        document = plan_document(conform_plan_version=version)
        with pytest.raises(PlanFormatError, match="must be a whole number, one of 1 and 2"):
            ConformPlan.from_json(text_of(document))

    def test_the_version_error_is_a_format_error_and_a_resolve_error(self) -> None:
        assert issubclass(PlanVersionError, PlanFormatError)
        assert issubclass(PlanFormatError, ResolveError)

    @pytest.mark.parametrize(
        "pointer",
        [
            "/manifest",
            "/prepared",
            "/project",
            "/media/0",
            "/segments/1",
            "/skipped/0",
            "/audio_tracks/0",
            "/stems/0",
            "/captions/0",
            "/markers/0",
            "/findings/0",
            "/totals",
        ],
    )
    def test_an_unknown_key_in_a_nested_object_is_refused(self, pointer: str) -> None:
        document = edited(plan_document(), f"{pointer}/extra", 1)
        with pytest.raises(PlanFormatError, match=f"{pointer} has unknown 'extra'"):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize(
        "pointer",
        [
            "/manifest/path",
            "/prepared/sha256",
            "/project/width",
            "/media/1/audio_rate",
            "/segments/0/source_in",
            "/skipped/0/reason",
            "/skipped/0/insert",
            "/audio_tracks/0/lane",
            "/stems/0/gain_db",
            "/captions/0/text",
            "/markers/0/note",
            "/findings/0/message",
            "/totals/seconds",
            "/totals/inserts",
            "/totals/inserts_skipped",
        ],
    )
    def test_a_missing_key_in_a_nested_object_is_refused(self, pointer: str) -> None:
        parent, _, key = pointer.rpartition("/")
        with pytest.raises(PlanFormatError, match=f"{parent} lacks '{key}'"):
            ConformPlan.from_json(text_of(without(plan_document(), pointer)))

    @pytest.mark.parametrize("number", [0, 1])
    def test_a_plan_written_before_channel_counts_reads_them_as_unknown(self, number: int) -> None:
        document = without(json.loads(CHANNELS.to_json()), f"/media/{number}/audio_channels")
        read = ConformPlan.from_json(text_of(document))
        assert read.media[number].audio_channels is None
        assert read.media[1 - number] == CHANNELS.media[1 - number]

    def test_a_plan_written_before_the_fit_reads_it_as_unknown_and_sets_no_scaling(self) -> None:
        document = json.loads(make_plan(project=project(fit="crop")).to_json())
        document["settings"].pop()

        read = ConformPlan.from_json(text_of(without(document, "/project/fit")))

        assert (read.project.fit, len(read.settings)) == (None, 4)

    def test_the_fit_is_written_and_read_back(self) -> None:
        plan = make_plan(project=project(fit="crop"))

        assert ConformPlan.from_json(plan.to_json()) == plan
        assert json.loads(plan.to_json())["settings"][-1] == [
            "timelineInputResMismatchBehavior",
            "centerCrop",
        ]

    def test_the_take_sound_and_the_mutes_are_written_and_read_back(self) -> None:
        document = json.loads(MUTED.to_json())

        assert ConformPlan.from_json(MUTED.to_json()) == MUTED
        assert (document["project"]["take_sound"], document["segments"][0]["muted"]) == (
            "none",
            True,
        )

    @pytest.mark.parametrize(
        ("pointer", "expected"),
        [("/project/take_sound", (None, True)), ("/segments/0/muted", ("none", None))],
    )
    def test_a_plan_written_before_the_take_sound_reads_it_as_unknown(
        self, pointer: str, expected: tuple[str | None, bool | None]
    ) -> None:
        read = ConformPlan.from_json(text_of(without(json.loads(MUTED.to_json()), pointer)))

        assert (read.project.take_sound, read.segments[0].muted) == expected

    def test_a_ducked_stem_is_written_and_read_back_and_an_older_plan_reads_it_as_plain(
        self,
    ) -> None:
        plan = make_plan(stems=(bed_stem(duck_priority=1, ducked=True),))
        older = without(json.loads(plan.to_json()), "/stems/0/ducked")

        assert ConformPlan.from_json(plan.to_json()) == plan
        assert ConformPlan.from_json(text_of(older)).stems[0].ducked is False

    def test_a_take_kept_for_an_unstated_audio_content_is_written_and_read_back(self) -> None:
        plan = make_plan(segments=(shot_segment(muted=False, audio_unstated=True), gap_segment()))

        assert ConformPlan.from_json(plan.to_json()) == plan

    def test_a_plan_written_before_audio_unstated_reads_every_take_as_stated(self) -> None:
        plan = make_plan(segments=(shot_segment(muted=False, audio_unstated=True), gap_segment()))
        document = without(json.loads(plan.to_json()), "/segments/0/audio_unstated")

        assert ConformPlan.from_json(text_of(document)).segments[0].audio_unstated is False

    def test_a_key_shot_is_written_and_read_back_and_an_older_plan_reads_no_key(self) -> None:
        plan = insert_plan(
            segments=(shot_segment(key="turn"), gap_segment(key="ending")),
            inserts=(insert_placement(key="opening"),),
        )
        older = json.loads(plan.to_json())
        for pointer in ("/segments/0/key", "/segments/1/key", "/inserts/0/key"):
            older = without(older, pointer)

        assert ConformPlan.from_json(plan.to_json()) == plan
        read = ConformPlan.from_json(text_of(older))
        keys = [segment.key for segment in read.segments] + [part.key for part in read.inserts]
        assert keys == [None, None, None]

    @pytest.mark.parametrize("pointer", ["/manifest", "/project", "/segments/0", "/totals"])
    @pytest.mark.parametrize("value", [None, [], 3, "text"])
    def test_a_nested_object_must_be_an_object(self, pointer: str, value: object) -> None:
        with pytest.raises(PlanFormatError, match=f"{pointer} must be a JSON object"):
            ConformPlan.from_json(text_of(edited(plan_document(), pointer, value)))

    @pytest.mark.parametrize(
        "key",
        [
            "media",
            "segments",
            "inserts",
            "skipped",
            "audio_tracks",
            "stems",
            "captions",
            "markers",
            "findings",
        ],
    )
    @pytest.mark.parametrize("value", [None, {}, "text", 3])
    def test_a_section_must_be_a_list(self, key: str, value: object) -> None:
        with pytest.raises(PlanFormatError, match=f"/{key} must be a list"):
            ConformPlan.from_json(text_of(edited(plan_document(), f"/{key}", value)))

    @pytest.mark.parametrize(
        ("pointer", "value", "message"),
        [
            ("/segments/0/frames", True, "/segments/0: frames must be a whole number, 1 or more"),
            ("/segments/0/frames", 96.0, "/segments/0: frames must be a whole number"),
            ("/segments/0/frames", "96", "/segments/0: frames must be a whole number"),
            ("/segments/0/frames", 0, "/segments/0: frames must be a whole number, 1 or more"),
            (
                "/segments/0/start_frame",
                -1,
                "/segments/0: start_frame must be a whole number, 0 or",
            ),
            ("/segments/1/reason", "bogus", "/segments/1: reason must be one of status_planned"),
            ("/segments/0/kind", "clip", "/segments/0: kind must be one of shot, gap"),
            ("/manifest/sha256", "xyz", "/manifest: sha256 must be 64 lowercase hex digits"),
            ("/manifest/path", "relative.json", "/manifest: path must be an absolute path"),
            ("/prepared/path", 7, "/prepared: path must be an absolute path"),
            (
                "/project/timeline_fps",
                0,
                "/project: timeline_fps must be a whole number, 1 or more",
            ),
            ("/project/timeline_fps", 23.976, "/project: timeline_fps must be a whole number"),
            ("/project/fit", "stretch", "/project: fit must be one of fill, fit, crop"),
            ("/project/take_sound", "mute", "/project: take_sound must be one of by_content"),
            ("/segments/0/muted", 1, "/segments/0: muted must be true or false"),
            ("/segments/1/muted", False, "/segments/1: gap segment 's02' has no sound to mute"),
            ("/segments/0/audio_unstated", None, "/segments/0: audio_unstated must be true or"),
            ("/segments/0/dissolve_in", 1, "/segments/0: dissolve_in must be a whole number, 2 or"),
            ("/segments/1/dissolve_in", 2, "/segments/1: gap segment 's02' has no picture to"),
            ("/segments/0/key", "hook", "/segments/0: key must be one of opening, turn, ending"),
            ("/media/0/bytes", -5, "/media/0: bytes must be a whole number, 1 or more"),
            ("/media/0/kind", "image", "/media/0: kind must be one of video, audio"),
            ("/media/1/has_audio", 1, "/media/1: has_audio must be true or false"),
            ("/media/0/audio_channels", 0, "/media/0: audio_channels must be a whole number, 1 or"),
            ("/media/1/audio_channels", 2.0, "/media/1: audio_channels must be a whole number"),
            ("/stems/0/gain_db", "loud", "/stems/0: gain_db must be a finite number"),
            ("/stems/0/track", 1, "/stems/0: track must be 2 or more"),
            ("/audio_tracks/0/index", 1, "/audio_tracks/0: index must be 2 or more"),
            ("/captions/0/end_frame", 10, "/captions/0: caption 'line' ends at frame 10"),
            ("/markers/0/color", "Green", "/markers/0: color must be one of Red, Yellow, Blue"),
            ("/markers/0/duration", 0, "/markers/0: duration must be a whole number, 1 or more"),
            ("/findings/0/level", "info", "/findings/0: level must be 'warn' or 'fail'"),
            ("/findings/0/code", "", "/findings/0: code must be a non-empty text"),
            ("/skipped/0/shot_id", "no good", "/skipped/0: shot_id must be an id"),
        ],
    )
    def test_a_value_the_plan_cannot_hold_is_refused_at_its_place(
        self, pointer: str, value: object, message: str
    ) -> None:
        document = edited(plan_document(), pointer, value)
        with pytest.raises(PlanFormatError, match=message):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize("stamp", ["2026-10-19 09:30:00Z", "2026-02-30T00:00:00Z", None])
    def test_a_created_at_the_plan_cannot_hold_is_refused(self, stamp: object) -> None:
        document = plan_document(created_at=stamp)
        with pytest.raises(PlanFormatError, match="created_at"):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize(
        ("edit", "message"),
        [
            (
                lambda d: edited(d, "/segments", list(reversed(d["segments"]))),
                "starts at frame 0, before",
            ),
            (lambda d: edited(d, "/segments/0/media_key", "shot:zz"), "which media does not list"),
            (lambda d: edited(d, "/media", d["media"][1:]), "which media does not list"),
            (lambda d: edited(d, "/segments/1/shot_id", "s01"), "shot 's01' appears twice"),
            (lambda d: edited(d, "/skipped/0/shot_id", "s01"), "has a segment and is also skipped"),
            (
                lambda d: edited(d, "/stems/0/track", 5),
                "stem 'bed' is on track 5, which is not listed",
            ),
            (lambda d: edited(d, "/audio_tracks/0/kind", "voice"), "is a music on a voice track"),
            (lambda d: edited(d, "/markers", d["markers"] * 2), "two markers share frame 96"),
            (lambda d: edited(d, "/captions/0/end_frame", 500), "after the pictures at frame 192"),
        ],
        ids=[
            "order",
            "key",
            "no media",
            "dup shot",
            "skipped",
            "track",
            "kind",
            "marker",
            "caption",
        ],
    )
    def test_a_file_whose_parts_disagree_is_refused(
        self, edit: Callable[[dict[str, Any]], dict[str, Any]], message: str
    ) -> None:
        with pytest.raises(PlanFormatError, match=message):
            ConformPlan.from_json(text_of(edit(plan_document())))

    @pytest.mark.parametrize(
        "settings",
        [
            [],
            [["useCustomSettings", "1"]],
            [["timelineFrameRate", "24"], ["useCustomSettings", "1"]],
            [
                ["useCustomSettings", "1"],
                ["timelineResolutionWidth", "720"],
                ["timelineResolutionHeight", "1280"],
                ["timelineFrameRate", "25"],
            ],
            [
                ["useCustomSettings", 1],
                ["timelineResolutionWidth", 720],
                ["timelineResolutionHeight", 1280],
                ["timelineFrameRate", 24],
            ],
            [
                ["useCustomSettings", "1"],
                ["timelineResolutionWidth", "720"],
                ["timelineResolutionHeight", "1280"],
                ["timelineFrameRate", "24"],
                ["timelineInputResMismatchBehavior", "scaleToCrop"],
            ],
        ],
        ids=["empty", "short", "order", "rate", "numbers", "a scaling the project has no fit for"],
    )
    def test_settings_that_do_not_follow_from_the_project_are_refused(
        self, settings: object
    ) -> None:
        document = plan_document(settings=settings)
        with pytest.raises(PlanFormatError, match="/settings do not follow from /project"):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize(
        ("claimed", "findings", "says"),
        [
            (True, [], "false"),
            (False, [asdict(finding("fail"))], "true"),
            (1, [], "false"),
            (None, [], "false"),
        ],
    )
    def test_a_blocked_flag_that_disagrees_with_the_findings_is_refused(
        self, claimed: object, findings: list[dict[str, str]], says: str
    ) -> None:
        document = plan_document(blocked=claimed, findings=findings)
        with pytest.raises(PlanFormatError, match=f"/blocked is .* findings make it {says}"):
            ConformPlan.from_json(text_of(document))

    @pytest.mark.parametrize(
        "key", ["frames", "seconds", "placed", "gaps", "skipped", "inserts", "inserts_skipped"]
    )
    def test_totals_that_disagree_with_the_segments_are_refused(self, key: str) -> None:
        document = plan_document()
        document = edited(document, f"/totals/{key}", document["totals"][key] + 1)
        with pytest.raises(PlanFormatError, match=r"/totals say .* the segments add up to"):
            ConformPlan.from_json(text_of(document))

    def test_a_blocked_plan_is_read_back_blocked(self) -> None:
        plan = make_plan(findings=(finding("fail", code="must_unavailable", path="/shots/1"),))
        assert ConformPlan.from_json(plan.to_json()).blocked is True

    def test_two_plans_with_other_hashes_are_other_plans(self) -> None:
        other = make_plan(
            manifest=manifest_ref(sha256=OTHER_HASH), prepared=prepared_ref(sha256=HASH)
        )
        assert other != make_plan()


class TestDissolves:
    def test_a_dissolve_is_written_and_read_back(self) -> None:
        plan = dissolving(2)

        assert ConformPlan.from_json(plan.to_json()) == plan
        assert json.loads(plan.to_json())["segments"][1]["dissolve_in"] == 2

    def test_a_plan_written_before_dissolves_cuts_every_shot(self) -> None:
        document = without(json.loads(dissolving(2).to_json()), "/segments/1/dissolve_in")

        assert ConformPlan.from_json(text_of(document)).segments[1].dissolve_in is None

    @pytest.mark.parametrize(
        ("frames", "second", "message"),
        [
            pytest.param(
                4,
                {},
                "needs 2 frames before the window of its take and 2 after the window of "
                "the take before; they hold 12 and 1",
                id="beyond the tail",
            ),
            pytest.param(4, {"source_in": 1, "source_out": 97}, "they hold 1 and 1", id="head"),
            pytest.param(2, {"start_frame": 100}, "has no take ending at its cut", id="apart"),
        ],
    )
    def test_a_dissolve_the_takes_cannot_hold_is_refused(
        self, frames: int, second: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            dissolving(frames, **second)

    def test_the_first_shot_has_no_shot_to_dissolve_from(self) -> None:
        with pytest.raises(ValueError, match="the dissolve into shot 's01' has no take ending"):
            make_plan(segments=(shot_segment(dissolve_in=2), gap_segment()))

    def test_a_dissolve_from_a_gap_is_refused(self) -> None:
        after_gap = shot_segment(
            shot_id="s04", media_key="shot:s02", start_frame=192, source_in=12, source_out=108
        )
        segments = (shot_segment(), gap_segment(), replace(after_gap, dissolve_in=2))

        with pytest.raises(ValueError, match="joins a gap, which has no frames to dissolve over"):
            make_plan(media=(picture_file(), SECOND_TAKE, sound_file()), segments=segments)
