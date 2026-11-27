"""dvr-tracks: plan reads and changes nothing, apply needs a fresh backup and works on a copy, and
each outcome has its exit status."""

from __future__ import annotations

import io
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

import pytest
from conftest import ScriptedProbe
from dvrkit.guard_config import GuardConfig
from dvrkit.session import ResolveSession
from dvrkit.tracks_cli import (
    TrackSources,
    build_parser,
    execute,
    probed_channels,
    track_change,
)
from resolve_fakes import (
    DRP,
    FakeClip,
    FakeItem,
    FakeManager,
    FakeProject,
    FakeResolve,
    FakeTimeline,
    FakeUi,
    as_api,
)
from resolve_fakes.project import DEFAULT_SETTINGS

NOW = 1_800_000_000.0
MAX_AGE_S = 1800.0
CHANNELS = {"/media/voice.wav": 1, "/media/song.wav": 2}
ASK = ("--project", "studio", "--timeline", "cut", "--track", "A2=stereo")


class DialogUp(ScriptedProbe):
    """Sees a dialog once a call into Resolve began to wait on one."""

    def __init__(self, shown: threading.Event) -> None:
        super().__init__()
        self._shown = shown

    def is_open(self) -> bool:
        return self._shown.is_set()


class World:
    """A 24 fps project whose timeline "cut" has a voice on mono A2 and a song on stereo A3, and a
    backup folder holding one backup a minute old."""

    def __init__(self, folder: Path) -> None:
        ui = FakeUi()
        settings = {**DEFAULT_SETTINGS, "timelineFrameRate": 24.0}
        self.project = FakeProject("studio", settings, ui=ui)
        self.manager = FakeManager({"studio": self.project}, "studio")
        self.resolve = FakeResolve(self.manager, ui)
        self.probe: ScriptedProbe = ScriptedProbe()
        self.stuck = threading.Event()
        for path in CHANNELS:
            self.project.pool.root.clips.append(FakeClip(path.rsplit("/", 1)[1], 1000, path))
        self.cut = self.project.pool.CreateEmptyTimeline("cut")
        self.cut.AddTrack("audio", "mono")
        self.cut.AddTrack("audio", "stereo")
        for track, start, length, name in ((2, 0, 96, "voice.wav"), (3, 24, 240, "song.wav")):
            first = self.cut.GetStartFrame() + start
            self.cut.add(
                FakeItem(self.cut, "audio", track, first, first + length, (0, length), name)
            )
        self.backups = folder / "ResolveBackups"
        self.backups.mkdir()
        self.add_backup("studio_20261105.drp", age_s=60.0)

    def add_backup(self, name: str, age_s: float) -> None:
        path = self.backups / name
        path.write_bytes(DRP)
        os.utime(path, (NOW - age_s, NOW - age_s))

    def connect(self, project_name: str, open_if_needed: bool = False) -> ResolveSession:
        return ResolveSession(as_api(self.resolve), project_name, dialogs=self.probe)

    @property
    def sources(self) -> TrackSources:
        config = GuardConfig(backup_dir=self.backups, backup_max_age=MAX_AGE_S)
        return TrackSources(
            self.connect, lambda: config, lambda: NOW, self.stuck.set, 0.005, CHANNELS.get
        )

    def timeline_names(self) -> list[str]:
        return [each.name for each in self.project.timelines]

    def copy(self, name: str = "cut retyped") -> FakeTimeline:
        (found,) = [each for each in self.project.timelines if each.name == name]
        return found


@dataclass(frozen=True)
class Ran:
    code: int
    out: str
    err: str


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def run(world: World, *argv: str) -> Ran:
    args = build_parser().parse_args(argv)
    out, err = io.StringIO(), io.StringIO()
    code = execute(args, world.sources, out, err)
    return Ran(code, out.getvalue(), err.getvalue())


class TestPlan:
    def test_it_names_each_move_and_level_and_changes_nothing(self, world: World) -> None:
        ran = run(world, "plan", *ASK)

        assert ran.code == 0, ran.err
        assert ran.out.splitlines()[:5] == [
            "Retype of timeline 'cut' on a copy named 'cut retyped':",
            "  A2 (mono) becomes A4 (stereo)",
            "  A3 (stereo) becomes A5 (stereo)",
            "  A2@0 -> A4@0: +3 dB a side, run dvr-mix plan again",
            "  A3@24 -> A5@24: no level change",
        ]
        assert "remove A2, A3 of the copy by hand" in ran.out
        assert world.timeline_names() == ["cut"]
        assert world.manager.events == []

    def test_json_lists_the_items_and_what_to_remove(self, world: World) -> None:
        page = json.loads(run(world, "plan", *ASK, "--json").out)

        assert page["items"]["A2@0"] == {
            "to": "A4@0",
            "level": "+3 dB a side, run dvr-mix plan again",
        }
        assert (page["refusals"], page["remove"]) == ([], ["A2", "A3"])

    def test_a_refusal_exits_1(self, world: World) -> None:
        ran = run(world, "plan", "--project", "studio", "--timeline", "cut", "--track", "A2=mono")

        assert ran.code == 1
        assert "  A2 already reads mono" in ran.out.splitlines()

    def test_a_copy_name_that_is_taken_is_a_refusal(self, world: World) -> None:
        world.project.pool.CreateEmptyTimeline("cut retyped")

        ran = run(world, "plan", *ASK)

        assert ran.code == 1
        assert "a timeline named 'cut retyped' exists: give the copy another name (--copy)" in (
            ran.out
        )

    def test_another_open_project_cannot_be_read(self, world: World) -> None:
        ran = run(world, "plan", "--project", "other", "--timeline", "cut", "--track", "A2=stereo")

        assert ran.code == 2
        assert ran.err.startswith("dvr-tracks: the open project is 'studio', not 'other'")


class TestApply:
    def test_the_copy_gets_the_new_tracks_and_the_page_says_what_is_next(
        self, world: World
    ) -> None:
        ran = run(world, "apply", *ASK)

        assert ran.code == 0, ran.err
        assert world.copy().GetTrackSubType("audio", 4) == "stereo"
        assert (
            "Next: remove A2, A3 of 'cut retyped' by hand (right-click the track header, Delete "
            "Track), then run dvr-mix plan again"
        ) in ran.out

    def test_the_copy_can_be_named(self, world: World) -> None:
        ran = run(world, "apply", *ASK, "--copy", "cut stereo voice")

        assert ran.code == 0, ran.err
        assert world.timeline_names() == ["cut", "cut stereo voice"]

    def test_json_is_the_record(self, world: World) -> None:
        record = json.loads(run(world, "apply", *ASK, "--json").out)

        assert (record["copy"], record["remove"], record["problems"]) == (
            "cut retyped",
            ["A2", "A3"],
            [],
        )

    @pytest.mark.parametrize("age_s", [None, MAX_AGE_S + 60], ids=["none", "stale"])
    def test_without_a_fresh_backup_nothing_is_changed(
        self, world: World, age_s: float | None
    ) -> None:
        for each in world.backups.iterdir():
            each.unlink()
        if age_s is not None:
            world.add_backup("studio_old.drp", age_s)

        ran = run(world, "apply", *ASK)

        assert ran.code == 2
        assert ran.err.endswith("run dvr-backup first; nothing was changed\n")
        assert world.timeline_names() == ["cut"]

    def test_a_refused_plan_exits_2_with_nothing_changed(self, world: World) -> None:
        ran = run(world, "apply", "--project", "studio", "--timeline", "cut", "--track", "A2=mono")

        assert ran.code == 2
        assert ran.err == "dvr-tracks: A2 already reads mono; nothing was changed\n"

    def test_a_step_that_fails_on_the_copy_exits_1_and_names_it(self, world: World) -> None:
        world.manager.save_ok = False

        ran = run(world, "apply", *ASK)

        assert ran.code == 1
        assert ran.err.endswith(
            "the copy 'cut retyped' is part done and 'cut' is as it was: remove the copy by hand\n"
        )

    def test_a_dialog_that_stays_open_ends_the_script_with_a_notice(self, world: World) -> None:
        dialog = threading.Event()
        save = world.manager.SaveProject

        def blocked() -> bool:
            dialog.set()
            world.stuck.wait(5)
            return save()

        vars(world.manager)["SaveProject"] = blocked
        world.probe = DialogUp(dialog)

        ran = run(world, "apply", *ASK)

        assert world.stuck.is_set()
        assert "a dialog stays open in Resolve, so this script ends here. The copy" in ran.err

    def test_an_interrupt_exits_130(self, world: World) -> None:
        def interrupted() -> bool:
            raise KeyboardInterrupt

        vars(world.manager)["SaveProject"] = interrupted

        ran = run(world, "apply", *ASK)

        assert ran.code == 130
        assert "interrupted: the copy 'cut retyped' may be part done" in ran.err


def test_a_file_ffprobe_cannot_read_has_no_known_channels(tmp_path: Path) -> None:
    assert probed_channels(str(tmp_path / "missing.wav")) is None


class TestArguments:
    @pytest.mark.parametrize("text", ["A2=stereo", " A12=mono "])
    def test_a_track_and_its_layout(self, text: str) -> None:
        number, layout = track_change(text)

        assert (f"A{number}", layout) == tuple(text.strip().split("="))

    @pytest.mark.parametrize("given", ["A0=stereo", "A2=5.1", "2=stereo", "A2"])
    def test_what_is_no_track_and_layout_is_a_usage_error(self, given: str) -> None:
        with pytest.raises(SystemExit) as raised:
            build_parser().parse_args(["plan", *ASK[:4], "--track", given])
        assert raised.value.code == 2

    def test_a_track_asked_twice_exits_2(self, world: World) -> None:
        ran = run(world, "plan", *ASK, "--track", "A2=mono")

        assert (ran.code, ran.err) == (2, "dvr-tracks: A2 is asked twice\n")

    def test_the_track_is_required(self) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["apply", *ASK[:4]])
