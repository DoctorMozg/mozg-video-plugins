"""A talking piece with three inserts over its base: export, plan, bind and conform."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from .packages import (
    CLOSING_S,
    CLOSING_SHOT,
    KETTLE,
    KETTLE_AT_S,
    KETTLE_FRAME,
    KETTLE_S,
    MAIN_LINE_S,
    MOUTH,
    MOUTH_AT_S,
    MOUTH_FRAME,
    MOUTH_IN_S,
    MOUTH_OUT_S,
    MOUTH_S,
    MOUTH_TAKE_S,
    ROOM,
    ROOM_AT_S,
    ROOM_FRAME,
    ROOM_S,
    TALK_FRAME,
    TALK_LINE,
    TALK_S,
    TALK_SHOT,
    insert_package,
)
from .reading import finding_codes, insert_of, media_of, request_of, row_of
from .suite import requires_programs
from .workshop import (
    DELIVERED_SUFFIX,
    Bound,
    Conformed,
    Exported,
    Json,
    MakeWorkshop,
    Workshop,
    load,
)

pytestmark = requires_programs

TIMELINE_FPS = 24
INSERTS = (ROOM, KETTLE, MOUTH)
# H3 Max puts the target audio under the picture, so the base and the mouth play a voice; the
# kettle and the closing shot play a sound of their own. The room is silent.
SOUNDING = (TALK_SHOT, KETTLE, MOUTH, CLOSING_SHOT)
# The checks that read the inserts of a package, and the one that sums its shots to its runtime.
INSERT_RULES = {"SHT-054", "SHT-055", "SHT-056", "TIM-013"}


def frames(seconds: float) -> int:
    return round(seconds * TIMELINE_FPS)


def rules_that_found(report: Json) -> set[str]:
    return {each["rule"] for each in report["findings"]}


def rules_that_ran(report: Json) -> set[str]:
    return {each["rule"] for each in report["ran"]}


@dataclass(frozen=True)
class Talk:
    """The whole piece after each step."""

    workshop: Workshop
    package: Path
    exported: Exported
    bound: Bound
    conformed: Conformed


@pytest.fixture(scope="module")
def talk(make_workshop: MakeWorkshop) -> Talk:
    workshop = make_workshop("talk_inserts")
    package = workshop.place(insert_package())
    exported = workshop.export(package)
    ledger = workshop.deliver(exported.plan, sounding=SOUNDING)
    bound = workshop.bind(exported.skeleton, ledger)
    return Talk(workshop, package, exported, bound, workshop.conform(bound.manifest))


@pytest.fixture(scope="module")
def plan(talk: Talk) -> Json:
    return load(talk.exported.plan)


class TestThePackage:
    def test_the_checks_of_inserts_and_of_the_runtime_ran_and_found_nothing(
        self, talk: Talk
    ) -> None:
        report = talk.workshop.check(talk.package)

        assert rules_that_ran(report) >= INSERT_RULES
        assert rules_that_found(report) & INSERT_RULES == set()

    def test_a_runtime_that_counts_the_inserts_too_is_refused(
        self, make_workshop: MakeWorkshop
    ) -> None:
        workshop = make_workshop("runtime_counts_inserts")
        package = insert_package()
        package["brief"]["runtime_s"] = sum(each["planned_s"] for each in package["shots"])

        report = workshop.check(workshop.place(package))

        assert "TIM-013" in rules_that_found(report)


class TestTheGenerationPlan:
    def test_falkit_accepts_the_plan(self, talk: Talk) -> None:
        run = talk.workshop.suite.falkit("plan", "check", talk.exported.plan)

        assert run.status == 0, run.report

    def test_the_mouth_goes_to_image_to_video_on_its_own_frame(self, plan: Json) -> None:
        sent = request_of(plan, MOUTH)

        assert sent["endpoint"] == "minimax/h3-max/image-to-video"
        assert sent["input"]["image_url"] == f"@ref:{MOUTH_FRAME}"
        assert sent["input"]["duration"] == MOUTH_TAKE_S

    def test_the_mouth_follows_the_stretch_of_the_voice_under_its_take(self, plan: Json) -> None:
        # The take starts in_s before the window, which is at_s into the voice of the anchor.
        start = MOUTH_AT_S - MOUTH_IN_S
        sent = request_of(plan, MOUTH)

        assert sent["input"]["target_audio_url"] == (
            f"@part:{TALK_LINE}:{start:g}:{start + MOUTH_TAKE_S:g}"
        )

    def test_the_mouth_waits_for_its_frame_and_for_the_voice_it_is_cut_from(
        self, plan: Json
    ) -> None:
        sent = request_of(plan, MOUTH)
        order = [each["id"] for each in plan["requests"]]

        assert sent["depends_on"] == [MOUTH_FRAME, TALK_LINE]
        assert order.index(TALK_LINE) < order.index(MOUTH)
        assert order.index(MOUTH_FRAME) < order.index(MOUTH)

    def test_the_base_opens_on_its_frame_and_plays_the_whole_voice(self, plan: Json) -> None:
        sent = request_of(plan, TALK_SHOT)

        assert sent["endpoint"] == "minimax/h3-max/image-to-video"
        assert sent["input"]["image_url"] == f"@ref:{TALK_FRAME}"
        assert sent["input"]["target_audio_url"] == f"@ref:{TALK_LINE}"
        assert sent["depends_on"] == [TALK_FRAME, TALK_LINE]
        assert sent["input"]["duration"] == TALK_S

    @pytest.mark.parametrize(("name", "frame"), [(ROOM, ROOM_FRAME), (KETTLE, KETTLE_FRAME)])
    def test_the_other_inserts_follow_no_voice_and_open_on_their_own_frame_of_the_set(
        self, plan: Json, name: str, frame: str
    ) -> None:
        sent = request_of(plan, name)

        assert "target_audio_url" not in sent["input"]
        assert TALK_LINE not in sent.get("depends_on", [])
        assert sent["input"]["image_url"] == f"@ref:{frame}"
        assert request_of(plan, frame)["depends_on"] == ["harbour-plate"]


class TestTheSkeleton:
    def test_dvr_manifest_passes_it_strictly(self, talk: Talk) -> None:
        run = talk.workshop.suite.dvr_manifest("check", "--strict", talk.exported.skeleton)

        assert run.status == 0, run.report

    def test_each_insert_row_says_what_it_covers_and_what_it_does_to_the_sound(
        self, talk: Talk
    ) -> None:
        skeleton = load(talk.exported.skeleton)

        covered = {
            name: (row["insert_over"], row["at_s"], row["insert_sound"])
            for name, row in ((name, row_of(skeleton, name)) for name in INSERTS)
        }

        assert covered == {
            ROOM: (TALK_SHOT, ROOM_AT_S, "under"),
            KETTLE: (TALK_SHOT, KETTLE_AT_S, "add"),
            MOUTH: (TALK_SHOT, MOUTH_AT_S, "under"),
        }

    def test_the_rows_of_the_main_line_are_no_inserts_and_add_up_to_the_runtime(
        self, talk: Talk
    ) -> None:
        skeleton = load(talk.exported.skeleton)
        main = [each for each in skeleton["shots"] if "insert_over" not in each]

        assert [each["shot_id"] for each in main] == [TALK_SHOT, CLOSING_SHOT]
        assert sum(each["planned_s"] for each in main) == MAIN_LINE_S
        assert sum(each["planned_s"] for each in skeleton["shots"]) > MAIN_LINE_S


class TestBind:
    def test_every_shot_is_bound_to_its_file(self, talk: Talk) -> None:
        bound = load(talk.bound.manifest)

        assert [(each["shot_id"], each["status"]) for each in bound["shots"]] == [
            (TALK_SHOT, "ok"),
            (ROOM, "ok"),
            (KETTLE, "ok"),
            (MOUTH, "ok"),
            (CLOSING_SHOT, "ok"),
        ]

    def test_the_inserts_keep_their_fields_through_the_bind(self, talk: Talk) -> None:
        skeleton, bound = load(talk.exported.skeleton), load(talk.bound.manifest)
        kept = ("insert_over", "at_s", "insert_sound", "planned_s")

        for name in INSERTS:
            assert {key: row_of(bound, name)[key] for key in kept} == {
                key: row_of(skeleton, name)[key] for key in kept
            }

    def test_the_window_of_the_mouth_is_counted_in_frames_of_its_take(self, talk: Talk) -> None:
        mouth = row_of(load(talk.bound.manifest), MOUTH)

        assert (mouth["source_in_frame"], mouth["source_out_frame"]) == (
            frames(MOUTH_IN_S),
            frames(MOUTH_OUT_S),
        )

    def test_the_bound_manifest_passes_the_checker_with_its_files(self, talk: Talk) -> None:
        run = talk.workshop.suite.dvr_manifest("check", "--strict", "--files", talk.bound.manifest)

        assert run.status == 0, run.report


class TestTheConformPlan:
    def test_the_plan_is_version_2_and_not_blocked(self, talk: Talk) -> None:
        assert talk.conformed.run.status == 0, talk.conformed.run.report
        assert talk.conformed.plan["conform_plan_version"] == 2
        assert talk.conformed.plan["blocked"] is False
        assert finding_codes(talk.conformed.plan, "fail") == []

    def test_the_main_line_is_one_segment_a_shot_and_the_inserts_add_no_time(
        self, talk: Talk
    ) -> None:
        plan = talk.conformed.plan

        assert [
            (each["shot_id"], each["kind"], each["start_frame"], each["frames"])
            for each in plan["segments"]
        ] == [
            (TALK_SHOT, "shot", 0, frames(TALK_S)),
            (CLOSING_SHOT, "shot", frames(TALK_S), frames(CLOSING_S)),
        ]
        assert plan["totals"]["frames"] == frames(MAIN_LINE_S)
        assert plan["totals"]["inserts"] == len(INSERTS)

    def test_the_base_brings_the_sound_of_the_first_audio_track_and_no_insert_lane_is_it(
        self, talk: Talk
    ) -> None:
        plan = talk.conformed.plan

        assert media_of(plan, f"shot:{TALK_SHOT}")["has_audio"] is True
        assert 1 not in [each["index"] for each in plan["audio_tracks"]]

    @pytest.mark.parametrize(
        ("name", "at_s", "length_s"),
        [
            pytest.param(ROOM, ROOM_AT_S, ROOM_S, id="room"),
            pytest.param(KETTLE, KETTLE_AT_S, KETTLE_S, id="kettle"),
            pytest.param(MOUTH, MOUTH_AT_S, MOUTH_S, id="mouth"),
        ],
    )
    def test_an_insert_is_placed_over_the_base_on_the_second_video_track(
        self, talk: Talk, name: str, at_s: float, length_s: float
    ) -> None:
        placed = insert_of(talk.conformed.plan, name)

        assert (placed["track"], placed["start_frame"], placed["frames"]) == (
            2,
            frames(at_s),
            frames(length_s),
        )

    def test_the_mouth_plays_the_window_of_its_take_and_leaves_the_sound_under_it(
        self, talk: Talk
    ) -> None:
        placed = insert_of(talk.conformed.plan, MOUTH)

        assert (placed["source_in"], placed["source_out"]) == (
            frames(MOUTH_IN_S),
            frames(MOUTH_OUT_S),
        )
        assert (placed["sound"], placed["sound_track"]) == ("under", None)

    @pytest.mark.parametrize(
        ("name", "sound", "lane"),
        [
            pytest.param(ROOM, "under", None, id="the room is silent"),
            pytest.param(KETTLE, "add", 2, id="the kettle sounds beside the talk"),
        ],
    )
    def test_an_insert_says_where_its_sound_plays(
        self, talk: Talk, name: str, sound: str, lane: int | None
    ) -> None:
        placed = insert_of(talk.conformed.plan, name)

        assert (placed["sound"], placed["sound_track"]) == (sound, lane)

    def test_only_the_kettle_has_a_lane_of_its_own(self, talk: Talk) -> None:
        assert talk.conformed.plan["audio_tracks"] == [{"index": 2, "kind": "insert", "lane": 0}]

    def test_the_lip_sync_voice_is_in_the_clip_and_not_laid_again(self, talk: Talk) -> None:
        assert talk.conformed.plan["stems"] == []


@dataclass(frozen=True)
class Lost:
    """The conform plan of the piece whose mouth file is gone, and the reason the plan names."""

    conformed: Conformed
    reason: str


@pytest.fixture(scope="module", params=[("bind", "status_missing"), ("plan", "file_unreadable")])
def without_mouth(request: pytest.FixtureRequest, make_workshop: MakeWorkshop) -> Lost:
    """The mouth file is gone before the bind reads the ledger, or after the manifest is written."""
    when, reason = request.param
    workshop = make_workshop(f"mouth_gone_at_{when}")
    exported = workshop.export(workshop.place(insert_package()))
    ledger = workshop.deliver(exported.plan, sounding=SOUNDING)
    mouth = ledger.parent / "generated" / f"{MOUTH}{DELIVERED_SUFFIX['video']}"
    if when == "bind":
        mouth.unlink()
    bound = workshop.bind(exported.skeleton, ledger)
    if when == "plan":
        mouth.unlink()
    return Lost(workshop.conform(bound.manifest), reason)


class TestAMouthThatIsGone:
    def test_the_insert_is_left_out_as_an_insert_for_the_reason_of_the_step(
        self, without_mouth: Lost
    ) -> None:
        plan = without_mouth.conformed.plan

        assert plan["skipped"] == [
            {"shot_id": MOUTH, "scene_id": "sc1", "reason": without_mouth.reason, "insert": True}
        ]
        assert MOUTH not in [each["shot_id"] for each in plan["inserts"]]
        assert plan["totals"]["inserts_skipped"] == 1

    def test_the_plan_is_not_blocked_and_says_so_in_a_warning(self, without_mouth: Lost) -> None:
        conformed = without_mouth.conformed

        assert conformed.run.status == 0, conformed.run.report
        assert conformed.plan["blocked"] is False
        assert finding_codes(conformed.plan, "fail") == []
        assert without_mouth.reason in finding_codes(conformed.plan, "warn")

    def test_the_main_line_and_the_other_inserts_are_what_they_were(
        self, talk: Talk, without_mouth: Lost
    ) -> None:
        whole, left = talk.conformed.plan, without_mouth.conformed.plan

        assert left["segments"] == whole["segments"]
        assert left["totals"]["frames"] == whole["totals"]["frames"]
        assert left["inserts"] == [each for each in whole["inserts"] if each["shot_id"] != MOUTH]
        assert left["audio_tracks"] == whole["audio_tracks"]
