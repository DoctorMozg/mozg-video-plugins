"""The read-back of a built timeline against its plan: one finding for each way they differ."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from audit_docs import Built, answer_none
from conform_apply_docs import (
    FULL,
    CallLog,
    InsertSpec,
    PlanSpec,
    Recorded,
    ShotSpec,
    World,
    change_answer,
)
from dvrkit.conform_audit import (
    AuditScope,
    PlacedShot,
    TimelineAuditor,
    has_failed,
    placed_shots,
)
from dvrkit.conform_values import Segment
from dvrkit.manifest_checks import Finding
from resolve_fakes import FakeItem, FakeTimeline, as_api


@pytest.fixture
def built(tmp_path: Path) -> Built:
    return Built(World(tmp_path))


class TestCleanTimeline:
    def test_a_timeline_laid_out_like_the_plan_has_no_finding(self, built: Built) -> None:
        assert built.audit() == ()

    def test_pictures_without_sound_and_no_stems_leave_a1_empty_and_are_clean(
        self, tmp_path: Path
    ) -> None:
        silent = Built(World(tmp_path), PlanSpec(shots=(ShotSpec("a", sound=False),)))
        assert silent.audit() == ()
        assert silent.timeline.GetItemListInTrack("audio", 1) == []


def drop_first_picture(built: Built) -> None:
    built.timeline.items.remove(built.item("video", 1))


def shorten_first_picture(built: Built) -> None:
    built.item("video", 1).end -= 1


def move_source_of_first_picture(built: Built) -> None:
    built.item("video", 1).source = (1, 25)


def add_a_second_video_track(built: Built) -> None:
    built.timeline.tracks["video"] = 2


def put_stray_picture(built: Built, frame: int) -> None:
    begin = built.origin + frame
    built.timeline.add(FakeItem(built.timeline, "video", 1, begin, begin + 2, (0, 2), "stray"))


def add_a_stray_picture(built: Built) -> None:
    put_stray_picture(built, 20)


def drop_last_picture(built: Built) -> None:
    built.timeline.items.remove(built.item("video", 1, 1))


def backwards(items: list[FakeItem]) -> list[FakeItem]:
    return items[::-1]


def not_sound(kind: str, track: int) -> bool:
    return kind != "audio"


def forget_the_start_of_first_picture(built: Built) -> None:
    answer_none(built.item("video", 1), "GetStart")


class TestPictures:
    @pytest.mark.parametrize(
        ("damage", "expected"),
        [
            pytest.param(
                add_a_second_video_track,
                [("video_track_count", "", "the timeline has 2 video tracks, the plan needs 1")],
                id="second-track",
            ),
            pytest.param(
                drop_first_picture,
                [("picture_missing", "/segments/0", "shot a is not on V1 at frame 0")],
                id="missing",
            ),
            pytest.param(
                drop_last_picture,
                [("picture_missing", "/segments/2", "shot b is not on V1 at frame 36")],
                id="missing-after-a-gap",
            ),
            pytest.param(
                shorten_first_picture,
                [
                    (
                        "picture_length",
                        "/segments/0",
                        "shot a lasts 23 frames on V1, the plan says 24",
                    )
                ],
                id="length",
            ),
            pytest.param(
                move_source_of_first_picture,
                [
                    (
                        "picture_source",
                        "/segments/0",
                        "shot a starts at source frame 1, the plan says 0",
                    )
                ],
                id="source",
            ),
            pytest.param(
                add_a_stray_picture,
                [("picture_unexpected", "", "V1 holds an item at frame 20 that the plan lacks")],
                id="stray",
            ),
            pytest.param(
                forget_the_start_of_first_picture,
                [
                    ("picture_unreadable", "", "V1 holds an item with no start"),
                    ("picture_missing", "/segments/0", "shot a is not on V1 at frame 0"),
                ],
                id="unreadable-start",
            ),
        ],
    )
    def test_each_difference_is_a_failure_in_its_place_and_nothing_else(
        self, built: Built, damage: Callable[[Built], None], expected: list[tuple[str, str, str]]
    ) -> None:
        damage(built)
        assert [(f.level, f.code, f.path, f.message) for f in built.audit()] == [
            ("fail", *mark) for mark in expected
        ]

    def test_a_timeline_without_a_video_track_says_so_before_anything_else(
        self, built: Built
    ) -> None:
        built.timeline.tracks["video"] = 0
        assert built.audit()[0] == Finding(
            "fail", "video_track_count", "", "the timeline has 0 video tracks, the plan needs 1"
        )

    def test_strays_are_listed_by_frame_and_cues_matched_whatever_order_the_timeline_answers(
        self, built: Built, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        put_stray_picture(built, 30)
        put_stray_picture(built, 20)
        change_answer(monkeypatch, FakeTimeline, "GetItemListInTrack", backwards, when=not_sound)
        assert [f.message for f in built.audit()] == [
            "V1 holds an item at frame 20 that the plan lacks",
            "V1 holds an item at frame 30 that the plan lacks",
        ]

    def test_a_shot_after_a_gap_is_found_by_its_plan_frame_and_a_late_one_is_a_stray(
        self, built: Built
    ) -> None:
        built.item("video", 1, 1).start += 1
        assert built.marks() == [
            ("fail", "picture_missing", "/segments/2"),
            ("fail", "picture_unexpected", ""),
        ]


class TestSounds:
    def test_a_missing_sound_of_a_picture_is_a_mismatch_of_a1(self, built: Built) -> None:
        built.timeline.items.remove(built.item("audio", 1))
        findings = built.audit()
        assert [(f.level, f.code, f.path) for f in findings] == [
            ("fail", "audio_mismatch", "/segments")
        ]
        assert findings[0].message == "A1 (sound of the pictures) items differ from the plan"

    def test_a_sound_of_a_picture_of_the_wrong_length_is_named_by_its_start(
        self, built: Built
    ) -> None:
        built.item("audio", 1).end -= 1
        assert built.audit()[0].message == "A1 (sound of the pictures) item at 0 length"

    def test_a_stem_that_starts_a_frame_late_is_a_mismatch_of_its_track(self, built: Built) -> None:
        stem = built.item("audio", 2)
        stem.start += 1
        stem.end += 1
        findings = built.audit()
        assert [(f.code, f.path) for f in findings] == [("audio_mismatch", "/audio_tracks/0")]
        assert findings[0].message == "A2 (voice) items differ from the plan"

    @pytest.mark.parametrize(("track", "kind", "start"), [(2, "voice", 5), (3, "music", 0)])
    def test_a_stem_with_another_gain_is_named_by_track_and_start(
        self, built: Built, track: int, kind: str, start: int
    ) -> None:
        built.item("audio", track).props["AudioVolume"] = 3.0
        assert [f.message for f in built.audit()] == [f"A{track} ({kind}) item at {start} volume"]

    @pytest.mark.parametrize(
        ("track", "message"),
        [
            (1, "A1 (sound of the pictures) item at 0 is switched off, the plan plays it"),
            (2, "A2 (voice) item at 5 is switched off, the plan plays it"),
            (3, "A3 (music) item at 0 is switched off, the plan plays it"),
        ],
    )
    def test_a_sound_switched_off_where_the_plan_plays_it_is_a_mismatch(
        self, built: Built, track: int, message: str
    ) -> None:
        built.item("audio", track).enabled = False
        findings = built.audit()
        assert [(f.level, f.code, f.message) for f in findings] == [
            ("fail", "audio_mismatch", message)
        ]

    def test_a_stem_of_the_wrong_length_is_named_by_track_and_start(self, built: Built) -> None:
        built.item("audio", 3).end -= 1
        assert [f.message for f in built.audit()] == ["A3 (music) item at 0 length"]

    def test_a_clip_on_a_track_the_plan_does_not_have_is_found(self, built: Built) -> None:
        built.timeline.tracks["audio"] = 4
        findings = built.audit()
        assert [(f.level, f.code, f.path) for f in findings] == [("fail", "audio_mismatch", "")]
        assert findings[0].message == "audio tracks above 3 exist, the timeline has 4"

    def test_without_stems_a2_is_already_one_track_too_many(self, tmp_path: Path) -> None:
        plain = Built(World(tmp_path), PlanSpec())
        plain.timeline.tracks["audio"] = 2
        assert [f.message for f in plain.audit()] == [
            "audio tracks above 1 exist, the timeline has 2"
        ]


INSERTED = PlanSpec(
    shots=(ShotSpec("a", 24), ShotSpec("b", 36, source_in=10)),
    inserts=(
        InsertSpec("i1", 6, 12),
        InsertSpec("i2", 10, 12, track=3, sound="add", sound_track=3),
        InsertSpec("i3", 30, 6, sound="own", sound_track=1),
    ),
)


@pytest.fixture
def inserted(tmp_path: Path) -> Built:
    return Built(World(tmp_path), INSERTED)


def a1_items(built: Built) -> list[FakeItem]:
    return built.timeline.GetItemListInTrack("audio", 1)


class TestInserts:
    def test_a_timeline_laid_out_like_the_plan_has_no_finding(self, inserted: Built) -> None:
        assert inserted.audit() == ()

    def test_the_lane_sound_of_a_ducking_insert_is_expected_like_an_added_one(
        self, tmp_path: Path
    ) -> None:
        ducking = InsertSpec("i2", 10, 12, track=3, sound="duck", sound_track=3)
        spec = replace(INSERTED, inserts=(INSERTED.inserts[0], ducking, INSERTED.inserts[2]))

        assert Built(World(tmp_path), spec).audit() == ()

    def test_an_insert_that_is_gone_is_a_failure_at_its_place(self, inserted: Built) -> None:
        inserted.timeline.items.remove(inserted.item("video", 2))

        assert [(f.code, f.path, f.message) for f in inserted.audit()] == [
            ("insert_missing", "/inserts/0", "insert i1 is not on V2 at frame 6")
        ]

    def test_an_insert_a_frame_late_is_missing_where_it_belongs_and_stray_where_it_is(
        self, inserted: Built
    ) -> None:
        inserted.item("video", 2).start += 1

        assert inserted.marks() == [
            ("fail", "insert_missing", "/inserts/0"),
            ("fail", "insert_unexpected", ""),
        ]

    def test_an_insert_on_the_wrong_track_is_missing_on_the_right_one(
        self, inserted: Built
    ) -> None:
        inserted.item("video", 2).track = 3

        assert inserted.marks() == [
            ("fail", "insert_missing", "/inserts/0"),
            ("fail", "insert_unexpected", ""),
        ]

    def test_an_insert_of_the_wrong_length_is_named(self, inserted: Built) -> None:
        inserted.item("video", 3).end -= 1

        assert [(f.code, f.path, f.message) for f in inserted.audit()] == [
            ("insert_length", "/inserts/1", "insert i2 lasts 11 frames on V3, the plan says 12")
        ]

    def test_an_insert_that_reads_from_the_wrong_frame_is_named(self, inserted: Built) -> None:
        inserted.item("video", 2, 1).source = (2, 8)

        assert [(f.code, f.path, f.message) for f in inserted.audit()] == [
            (
                "insert_source",
                "/inserts/2",
                "insert i3 starts at source frame 2, the plan says 0",
            )
        ]

    def test_an_item_above_v1_that_the_plan_lacks_is_a_stray(self, inserted: Built) -> None:
        begin = inserted.origin + 40
        inserted.timeline.add(
            FakeItem(inserted.timeline, "video", 2, begin, begin + 2, (0, 2), "stray")
        )

        assert [(f.code, f.message) for f in inserted.audit()] == [
            ("insert_unexpected", "V2 holds an item at frame 40 that the plan lacks")
        ]

    @pytest.mark.parametrize(("tracks", "needs"), [(2, 3), (4, 3), (1, 3)])
    def test_the_count_of_video_tracks_is_the_one_the_inserts_need(
        self, inserted: Built, tracks: int, needs: int
    ) -> None:
        inserted.timeline.tracks["video"] = tracks

        first = inserted.audit()[0]

        assert (first.code, first.message) == (
            "video_track_count",
            f"the timeline has {tracks} video tracks, the plan needs {needs}",
        )

    def test_the_picture_of_a_shot_under_an_insert_is_read_like_any_other(
        self, inserted: Built
    ) -> None:
        inserted.item("video", 1, 1).end -= 1

        assert [f.code for f in inserted.audit()] == ["picture_length"]


class TestSoundWithInserts:
    def test_a_piece_of_a1_that_is_gone_is_a_mismatch(self, inserted: Built) -> None:
        inserted.timeline.items.remove(a1_items(inserted)[1])

        assert [(f.code, f.path, f.message) for f in inserted.audit()] == [
            ("audio_mismatch", "/segments", "A1 (sound of the pictures) items differ from the plan")
        ]

    def test_a_shot_that_kept_its_whole_sound_under_an_insert_is_a_mismatch(
        self, inserted: Built
    ) -> None:
        for item in a1_items(inserted)[1:]:
            inserted.timeline.items.remove(item)
        begin = inserted.origin + 24
        whole = FakeItem(inserted.timeline, "audio", 1, begin, begin + 36, (10, 46), "b.mov")
        inserted.timeline.add(whole)

        assert [f.code for f in inserted.audit()] == ["audio_mismatch"]

    def test_the_sound_of_an_insert_of_the_wrong_length_is_named_by_its_start(
        self, inserted: Built
    ) -> None:
        a1_items(inserted)[2].end -= 1

        assert [f.message for f in inserted.audit()] == [
            "A1 (sound of the pictures) item at 30 length"
        ]

    def test_the_sound_an_insert_adds_is_read_on_its_lane(self, inserted: Built) -> None:
        inserted.item("audio", 3).start += 1

        assert [(f.code, f.path, f.message) for f in inserted.audit()] == [
            ("audio_mismatch", "/audio_tracks/0", "A3 (insert) items differ from the plan")
        ]

    def test_a_lane_that_holds_the_sound_of_an_insert_that_is_under_is_a_mismatch(
        self, inserted: Built
    ) -> None:
        begin = inserted.origin + 6
        stray = FakeItem(inserted.timeline, "audio", 3, begin, begin + 12, (0, 12), "i1")
        inserted.timeline.add(stray)

        assert [f.code for f in inserted.audit()] == ["audio_mismatch"]


class TestLayouts:
    @pytest.mark.parametrize(
        ("spec", "track", "path", "message"),
        [
            pytest.param(
                FULL,
                1,
                "/segments",
                "A1 (sound of the pictures) is mono, so its sound of 2 channels plays folded",
                id="pictures",
            ),
            pytest.param(
                INSERTED,
                3,
                "/audio_tracks/0",
                "A3 (insert) is mono, so its sound of 2 channels plays folded",
                id="insert lane",
            ),
        ],
    )
    def test_a_track_that_folds_its_stereo_sound_is_a_mismatch_of_that_track(
        self, tmp_path: Path, spec: PlanSpec, track: int, path: str, message: str
    ) -> None:
        built = Built(World(tmp_path), spec)
        built.timeline.audio_subtypes[track] = "mono"
        assert [(f.level, f.code, f.path, f.message) for f in built.audit()] == [
            ("fail", "audio_mismatch", path, message)
        ]

    def test_mono_stems_on_stereo_tracks_play_on_both_sides_and_are_clean(
        self, built: Built
    ) -> None:
        built.timeline.audio_subtypes.update({2: "stereo", 3: "stereo"})
        assert built.audit() == ()

    def test_a_track_whose_channels_the_plan_does_not_know_keeps_its_layout_unread(
        self, built: Built
    ) -> None:
        plan = built.files.plan
        unknown = tuple(replace(item, audio_channels=None) for item in plan.media)
        built.files = replace(built.files, plan=replace(plan, media=unknown))
        built.timeline.audio_subtypes[1] = "5.1"
        assert built.audit() == ()


class TestCaptions:
    @pytest.mark.parametrize("count", [0, None])
    def test_a_missing_subtitle_track_is_a_warning(self, built: Built, count: int | None) -> None:
        built.timeline.tracks["subtitle"] = count  # type: ignore[assignment]
        assert built.audit() == (
            Finding("warn", "caption_count", "/captions", "the timeline has no subtitle track"),
        )

    def test_a_cue_too_few_is_a_warning_with_both_counts(self, built: Built) -> None:
        built.timeline.items.remove(built.item("subtitle", 1))
        findings = built.audit()
        assert [(f.level, f.code, f.path) for f in findings] == [
            ("warn", "caption_count", "/captions")
        ]
        assert findings[0].message == "the subtitle track holds 1 cue(s), the plan has 2"

    def test_a_cue_too_many_is_a_warning_with_both_counts(self, built: Built) -> None:
        begin = built.origin + 70
        extra = FakeItem(built.timeline, "subtitle", 1, begin, begin + 2, (0, 0), "extra")
        built.timeline.add(extra)
        assert [f.message for f in built.audit()] == [
            "the subtitle track holds 3 cue(s), the plan has 2"
        ]

    def test_a_cue_without_a_start_is_not_counted(self, built: Built) -> None:
        answer_none(built.item("subtitle", 1), "GetStart")
        assert [f.message for f in built.audit()] == [
            "the subtitle track holds 1 cue(s), the plan has 2"
        ]

    @pytest.mark.parametrize(
        ("shift", "warned"),
        [
            (0, False),
            (1, False),
            (-1, False),
            (2, True),
            (-2, True),
        ],
    )
    def test_a_cue_may_move_one_frame_and_no_more(
        self, built: Built, shift: int, warned: bool
    ) -> None:
        first = built.item("subtitle", 1)
        first.start += shift
        findings = built.audit()
        assert [(f.level, f.code, f.path) for f in findings] == (
            [("warn", "caption_start", "/captions/0")] if warned else []
        )

    def test_the_message_names_the_cue_and_both_frames(self, built: Built) -> None:
        built.item("subtitle", 1).start += 5
        assert [f.message for f in built.audit()] == [
            "caption c1 starts at frame 7, the plan says 2"
        ]

    def test_a_build_without_captions_is_not_asked_for_them(self, built: Built) -> None:
        built.timeline.tracks["subtitle"] = 0
        assert built.audit(built.scope(captions=False)) == ()


class TestMarkers:
    def test_a_marker_that_is_not_there_is_a_warning(self, built: Built) -> None:
        del built.timeline.markers[30]
        findings = built.audit()
        assert [(f.level, f.code, f.path) for f in findings] == [
            ("warn", "marker_missing", "/markers/1")
        ]
        assert findings[0].message == "no marker at frame 30"

    @pytest.mark.parametrize(
        ("key", "value", "differs"),
        [
            ("color", "Red", "color"),
            ("name", "other", "name"),
            ("note", "text", "note"),
            ("duration", 5, "duration"),
        ],
    )
    def test_a_marker_that_differs_names_what_differs(
        self, built: Built, key: str, value: object, differs: str
    ) -> None:
        built.timeline.markers[30][key] = value
        findings = built.audit()
        assert [(f.level, f.code, f.path) for f in findings] == [
            ("warn", "marker_differs", "/markers/1")
        ]
        assert findings[0].message == f"the marker at frame 30 differs in {differs}"

    def test_all_that_differs_is_named_in_the_order_of_the_marker(self, built: Built) -> None:
        built.timeline.markers[30].update(color="Red", duration=9)
        assert built.audit()[0].message.endswith("differs in color, duration")

    def test_only_the_markers_that_were_placed_are_looked_for(self, built: Built) -> None:
        del built.timeline.markers[30]
        assert built.audit(built.scope(markers=(0,))) == ()

    def test_a_timeline_that_answers_no_markers_has_them_all_missing(self, built: Built) -> None:
        answer_none(built.timeline, "GetMarkers")
        assert [f.code for f in built.audit()] == ["marker_missing", "marker_missing"]


class TestWholeAudit:
    @staticmethod
    def damage_every_part(built: Built) -> None:
        shorten_first_picture(built)
        built.item("audio", 3).end -= 1
        built.item("subtitle", 1).start += 5
        del built.timeline.markers[30]

    def test_findings_come_pictures_first_then_sounds_captions_and_markers(
        self, built: Built
    ) -> None:
        self.damage_every_part(built)
        assert [f.code for f in built.audit()] == [
            "picture_length",
            "audio_mismatch",
            "caption_start",
            "marker_missing",
        ]

    def test_the_counts_of_failures_and_warnings_are_logged(
        self, built: Built, caplog: pytest.LogCaptureFixture
    ) -> None:
        self.damage_every_part(built)
        built.timeline.markers[0]["name"] = "other"
        with caplog.at_level(logging.INFO, logger="dvrkit.conform_audit"):
            built.audit()
        assert "audit: 2 failure(s), 3 warning(s)" in caplog.messages


class TestReadsOnly:
    def test_the_audit_asks_and_never_changes_anything(self, built: Built) -> None:
        log = CallLog()
        auditor = TimelineAuditor(built.files.plan, built.scope())
        auditor.audit(as_api(Recorded(built.timeline, log)))
        assert log.names
        assert all(name.startswith("Get") for name in log.names)


class TestScope:
    @pytest.mark.parametrize(
        ("origin", "captions", "message"),
        [(-1, True, "origin must be a whole number"), (86400, "yes", "captions must be true")],
    )
    def test_a_scope_that_makes_no_sense_is_refused(
        self, origin: int, captions: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            AuditScope(origin, captions, ())  # type: ignore[arg-type]

    def test_markers_given_as_a_list_are_kept_as_a_tuple(self) -> None:
        assert AuditScope(0, False, [0, 2]).markers == (0, 2)  # type: ignore[arg-type]

    def test_the_auditor_wants_a_plan_and_a_scope(self, built: Built) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan"):
            TimelineAuditor("plan", built.scope())  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="scope must be an AuditScope"):
            TimelineAuditor(built.files.plan, None)  # type: ignore[arg-type]


class TestHelpers:
    def test_placed_shots_lists_the_pictures_with_the_place_of_their_segments(
        self, built: Built
    ) -> None:
        assert placed_shots(built.files.plan) == (
            PlacedShot("/segments/0", "a", "shot:a", 0, 24, 0, 24),
            PlacedShot("/segments/2", "b", "shot:b", 10, 46, 36, 36),
        )

    def test_the_shots_of_something_that_is_no_plan_cannot_be_listed(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan, got 'plan'"):
            placed_shots("plan")  # type: ignore[arg-type]

    @pytest.mark.parametrize("missing", ["media_key", "source_in", "source_out"])
    def test_a_shot_segment_without_a_file_or_a_range_cannot_be_listed(
        self, built: Built, missing: str
    ) -> None:
        segment: Segment = built.files.plan.segments[0]
        object.__setattr__(segment, missing, None)
        with pytest.raises(ValueError, match="shot segment 'a' lacks a file or a source range"):
            placed_shots(built.files.plan)

    @pytest.mark.parametrize(
        ("levels", "failed"),
        [((), False), (("warn",), False), (("warn", "fail"), True), (("fail",), True)],
    )
    def test_only_a_fail_level_finding_fails(self, levels: tuple[str, ...], failed: bool) -> None:
        findings = [Finding(level, "x", "", "m") for level in levels]  # type: ignore[arg-type]
        assert has_failed(findings) is failed
