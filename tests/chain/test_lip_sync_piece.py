"""A piece with a line in lip-sync delivery goes down the suite: export, delivery, bind, plan."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from .packages import LIP_SYNC_LINE, LIP_SYNC_SHOT, MUSIC_CUE, lip_sync_package
from .reading import finding_codes, media_of, sha256_of, stem_of
from .suite import requires_programs
from .workshop import DELIVERED_SUFFIX, Bound, Conformed, Exported, MakeWorkshop, Workshop, load

pytestmark = requires_programs

VOICE_OVER_LINE = "narration_s01"
OTHER_LINE = "narration_other"


@dataclass(frozen=True)
class Talk:
    """The piece after each step, and the bind of a ledger whose speech names another line."""

    workshop: Workshop
    exported: Exported
    ledger: Path
    bound: Bound
    conformed: Conformed
    orphaned: Bound
    unmarked: Conformed


@pytest.fixture(scope="module")
def talk(make_workshop: MakeWorkshop) -> Talk:
    workshop = make_workshop("talk")
    exported = workshop.export(workshop.place(lip_sync_package()))
    ledger = workshop.deliver(exported.plan)
    bound = workshop.bind(exported.skeleton, ledger)
    elsewhere = workshop.relink(ledger, LIP_SYNC_LINE, {"narration_id": OTHER_LINE}, "other.json")
    return Talk(
        workshop,
        exported,
        ledger,
        bound,
        workshop.conform(bound.manifest),
        workshop.bind(exported.skeleton, elsewhere, name="orphaned"),
        unmarked_plan(workshop, exported, ledger),
    )


def unmarked_plan(workshop: Workshop, exported: Exported, ledger: Path) -> Conformed:
    """The conform plan of the piece whose lip-sync voice stem has lost its mark."""
    skeleton = load(exported.skeleton)
    stem_of(skeleton, LIP_SYNC_LINE).pop("lip_sync", None)
    bound = workshop.bind(
        workshop.save(skeleton, "unmarked_skeleton.json"), ledger, name="unmarked"
    )
    return workshop.conform(bound.manifest, name="unmarked_conform")


class TestTheSkeletonAndTheLedger:
    def test_falkit_accepts_the_plan_of_the_piece(self, talk: Talk) -> None:
        run = talk.workshop.suite.falkit("plan", "check", talk.exported.plan)

        assert run.status == 0, run.report

    def test_only_the_line_said_to_the_camera_is_marked_lip_sync(self, talk: Talk) -> None:
        stems = load(talk.exported.skeleton)["stems"]

        marked = {each["stem_id"]: each.get("lip_sync", False) for each in stems}

        assert marked == {VOICE_OVER_LINE: False, LIP_SYNC_LINE: True, MUSIC_CUE: False}

    def test_bind_gives_the_line_the_speech_the_ledger_delivered(self, talk: Talk) -> None:
        stem = stem_of(load(talk.bound.manifest), LIP_SYNC_LINE)
        delivered = (
            talk.ledger.parent / "generated" / f"{LIP_SYNC_LINE}{DELIVERED_SUFFIX['speech']}"
        )

        assert (stem["status"], stem["lip_sync"], stem["sha256"], Path(stem["file"]).name) == (
            "ok",
            True,
            sha256_of(delivered),
            delivered.name,
        )

    def test_the_bound_manifest_passes_the_checker_with_its_files(self, talk: Talk) -> None:
        run = talk.workshop.suite.dvr_manifest("check", "--strict", "--files", talk.bound.manifest)

        assert run.status == 0, run.report

    def test_a_speech_that_names_no_line_of_the_skeleton_joins_no_stem(self, talk: Talk) -> None:
        stem = stem_of(load(talk.orphaned.manifest), LIP_SYNC_LINE)

        assert stem["status"] == "planned"
        assert f"names narration '{OTHER_LINE}'" in talk.orphaned.run.out


class TestTheConformPlan:
    def test_the_plan_is_not_blocked(self, talk: Talk) -> None:
        assert talk.conformed.run.status == 0, talk.conformed.run.report
        assert talk.conformed.plan["blocked"] is False
        assert finding_codes(talk.conformed.plan, "fail") == []

    def test_the_voice_over_is_laid_on_a_track_and_the_lip_sync_voice_is_not(
        self, talk: Talk
    ) -> None:
        placed = [each["stem_id"] for each in talk.conformed.plan["stems"]]

        assert placed == [VOICE_OVER_LINE, MUSIC_CUE]

    def test_the_clip_of_the_line_carries_the_voice_in_its_own_sound(self, talk: Talk) -> None:
        assert media_of(talk.conformed.plan, f"shot:{LIP_SYNC_SHOT}")["has_audio"] is True

    def test_the_same_voice_without_its_mark_is_a_second_voice_over_the_clip(
        self, talk: Talk
    ) -> None:
        assert talk.unmarked.run.status == 1
        assert talk.unmarked.plan["blocked"] is True
        assert "voice_over_lipsync" in finding_codes(talk.unmarked.plan, "fail")
