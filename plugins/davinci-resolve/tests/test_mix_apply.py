"""dvr-mix apply on a fake Resolve: what it sets, what stops it before a change, what it records."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conform_apply_docs import PlanSpec, ShotSpec
from conftest import ScriptedProbe
from dvrkit.audio_items import Fades
from dvrkit.mix_apply import TASTE_FADES, UNEQUAL_FADES, MixFailed, MixRefused
from dvrkit.mix_fades import suggest_fades
from dvrkit.strict_json import loads_strict
from mix_apply_world import MixWorld


@pytest.fixture
def world(tmp_path: Path) -> MixWorld:
    return MixWorld(tmp_path)


def volume(world: MixWorld, track: int, index: int = 0) -> float:
    return float(world.sound(track, index).GetProperties()["AudioVolume"])


def gains_recorded(path: Path) -> dict[str, tuple[str, float | None, float | None]]:
    document = loads_strict(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return {
        label: (entry["gain"]["decision"], entry["gain"]["set_db"], entry["gain"]["read_db"])
        for label, entry in document["items"].items()
    }


class TestGains:
    def test_the_takes_get_their_target_and_the_stems_keep_their_planned_gain(
        self, world: MixWorld
    ) -> None:
        result = world.apply()

        assert result.succeeded
        assert [volume(world, 1, 0), volume(world, 1, 1), volume(world, 2), volume(world, 3)] == [
            3.0,
            3.0,
            0.0,
            -14.0,
        ]
        assert result.path == world.folder / "mix.json"
        assert gains_recorded(result.path) == {
            "A1@0:a": ("target", 3.0, 3.0),
            "A1@36:b": ("target", 3.0, 3.0),
            "A2@5:v": ("planned", None, 0.0),
            "A3@0:m": ("planned", None, -14.0),
        }

    def test_the_named_timeline_is_opened_and_saved_after_the_writes(self, world: MixWorld) -> None:
        world.apply()

        assert world.base.project.GetCurrentTimeline() is world.timeline
        assert world.set_calls() == ["SetProperties", "SetProperties", "SaveProject"]

    def test_a_stem_kind_with_a_target_is_set_and_a_capped_take_gets_the_top(
        self, world: MixWorld
    ) -> None:
        targets = {"takes": -23.0, "music": -30.0}
        result = world.apply(world.request(targets, bodies={"A1@0:a": -40.0}))

        assert (volume(world, 1, 0), volume(world, 3)) == (12.0, -4.0)
        assert result.path is not None
        recorded = gains_recorded(result.path)
        assert (recorded["A1@0:a"], recorded["A3@0:m"]) == (
            ("capped", 12.0, 12.0),
            ("target", -4.0, -4.0),
        )

    def test_a_stem_changed_by_hand_keeps_that_gain_when_its_kind_has_no_target(
        self, world: MixWorld
    ) -> None:
        world.sound(3).props["AudioVolume"] = -10.0

        result = world.apply()

        assert result.succeeded
        assert result.path is not None
        assert (volume(world, 3), gains_recorded(result.path)["A3@0:m"]) == (
            -10.0,
            ("planned", None, -10.0),
        )

    def test_a_muted_take_stays_switched_off_and_untouched(self, tmp_path: Path) -> None:
        spec = PlanSpec(shots=(ShotSpec("a", 24, muted=True), ShotSpec("b", 24)))
        world = MixWorld(tmp_path, spec)

        result = world.apply()

        muted = world.sound(1, 0)
        assert result.succeeded
        assert (muted.enabled, muted.props.get("AudioVolume")) == (False, None)
        assert result.path is not None
        assert gains_recorded(result.path)["A1@0:a"] == ("muted", None, 0.0)


class TestFades:
    def test_suggested_fades_are_set_read_back_and_marked_untested(self, world: MixWorld) -> None:
        suggested = {each.label: each.fades for each in suggest_fades(world.files.plan)}

        result = world.apply(world.request(fades=True))

        assert result.succeeded
        assert result.record.untested == (TASTE_FADES, UNEQUAL_FADES)
        recorded = {each.label: (each.fades_set, each.fades_read) for each in result.record.items}
        assert recorded == {
            label: (fades, (float(fades.fade_in), float(fades.fade_out)))
            for label, fades in suggested.items()
        }
        # The fake notes each call nobody measured: two fade lengths on one audio item.
        assert any(world.sound(1, index).untested for index in (0, 1))

    def test_a_fade_on_one_end_alone_was_measured_and_is_not_marked(self, world: MixWorld) -> None:
        request = world.request(fades=True)
        one_end = tuple(replace(each, fades=Fades(each.fades.fade_in, 0)) for each in request.fades)

        result = world.apply(replace(request, fades=one_end))

        assert result.succeeded
        assert result.record.untested == (TASTE_FADES,)
        assert not any(world.sound(1, index).untested for index in (0, 1))

    def test_fades_alone_change_no_gain(self, world: MixWorld) -> None:
        result = world.apply(world.request({}, fades=True))

        assert result.succeeded
        assert "SetProperties" not in world.set_calls()
        assert {each.decision for each in result.record.items} == {"kept", "planned"}


def remove_backup(world: MixWorld) -> None:
    world.backup.unlink()


def age_backup(world: MixWorld) -> None:
    world.backup.unlink()
    world.add_backup("harbour_old.drp", age_s=3600.0)


def drop_second_take(world: MixWorld) -> None:
    world.timeline.items.remove(world.sound(1, 1))


def switch_voice_off(world: MixWorld) -> None:
    world.sound(2).enabled = False


class TestRefused:
    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (remove_backup, "no project backup in .*: run dvr-backup first"),
            (age_backup, "is 60 min old, past the limit of 30 min: run dvr-backup first"),
            (drop_second_take, "holds no item where the plan puts A1@36:b"),
            (switch_voice_off, "A2@5:v read switched off where the plan plays them"),
        ],
    )
    def test_nothing_is_changed_or_recorded(
        self, world: MixWorld, change: Callable[[MixWorld], None], message: str
    ) -> None:
        change(world)

        with pytest.raises(MixRefused, match=message):
            world.apply()
        assert (world.set_calls(), (world.folder / "mix.json").exists()) == ([], False)

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"project": "other"}, "the open project is 'harbour', not 'other'"),
            ({"timeline": "nope"}, "timeline 'nope' is not in project 'harbour'"),
        ],
    )
    def test_another_project_or_timeline_is_refused(
        self, world: MixWorld, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(MixRefused, match=message):
            world.apply(world.request(**changes))
        assert world.set_calls() == []

    def test_a_dialog_check_that_cannot_look_stops_it_before_a_change(
        self, world: MixWorld
    ) -> None:
        world.base.probe = ScriptedProbe([OSError("no display")])

        with pytest.raises(OSError, match="no display"):
            world.apply()
        assert world.set_calls() == []


class TestFailed:
    def test_a_gain_not_taken_stops_before_the_save_and_names_the_backup(
        self, world: MixWorld
    ) -> None:
        world.sound(1, 1).ignore.add("AudioVolume")

        with pytest.raises(MixFailed, match=r"1 item\(s\) had been changed and the project was"):
            world.apply()
        assert world.set_calls() == ["SetProperties", "SetProperties"]
        assert not (world.folder / "mix.json").exists()

    def test_a_save_refused_names_the_backup(self, world: MixWorld) -> None:
        world.base.manager.save_ok = False

        with pytest.raises(MixFailed, match=str(world.backup)):
            world.apply()

    def test_a_gain_the_save_drops_is_a_problem_and_still_recorded(self, world: MixWorld) -> None:
        manager = world.base.manager
        save = manager.SaveProject

        def dropping() -> bool:
            world.sound(1, 0).props.pop("AudioVolume")
            return save()

        vars(manager)["SaveProject"] = dropping

        result = world.apply()

        assert result.problems == ("A1 item at 0 volume",)
        assert result.path is not None
        assert gains_recorded(result.path)["A1@0:a"] == ("target", 3.0, 0.0)

    def test_a_record_that_cannot_be_written_is_a_problem(
        self, world: MixWorld, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def full(*args: object) -> Path:
            raise OSError("disk full")

        monkeypatch.setattr("dvrkit.mix_apply.write_record", full)

        result = world.apply()

        assert (result.path, result.problems) == (
            None,
            (f"the mix record was not written into {world.folder}: disk full",),
        )
        assert volume(world, 1, 0) == 3.0


class TestRequest:
    def test_a_request_with_nothing_to_set_is_refused(self, world: MixWorld) -> None:
        with pytest.raises(ValueError, match="nothing to apply"):
            world.request({})

    def test_an_item_with_two_gains_is_refused(self, world: MixWorld) -> None:
        request = world.request()

        with pytest.raises(ValueError, match="an item has two gain decisions: A1@0:a"):
            replace(request, gains=(*request.gains, request.gains[0]))

    def test_a_fade_on_an_item_without_a_gain_is_refused(self, world: MixWorld) -> None:
        request = world.request(fades=True)

        with pytest.raises(ValueError, match="fades name items without a gain decision: A1@0:a"):
            replace(request, gains=request.gains[1:])
