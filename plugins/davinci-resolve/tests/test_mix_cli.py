"""dvr-mix plan: every sound item of a conform plan metered over the window it plays, the gains
proposed toward the targets given, and the fades and the summed mix when asked; dvr-mix apply:
those gains and fades set on a fake Resolve, and its exit statuses."""

from __future__ import annotations

import io
import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from conform_model_docs import (
    bed_stem,
    gap_segment,
    insert_lane,
    insert_placement,
    insert_plan,
    make_plan,
    music_track,
    picture_file,
    shot_segment,
    sound_file,
)
from conftest import ScriptedProbe
from dvrkit.conform_model import ConformPlan
from dvrkit.guard_config import GuardConfig
from dvrkit.mix_apply import TASTE_FADES, MixSources
from dvrkit.mix_cli import (
    CAPPED,
    FADE_CHOICES,
    TAMING,
    Metered,
    MixTools,
    PlayedWindow,
    build_parser,
    execute,
    meter_plan,
    played_windows,
)
from dvrkit.mix_fades import RULE
from dvrkit.mix_levels import ItemLevels, LevelError, Window
from dvrkit.mix_sum import EDGES_NOTE
from dvrkit.session import ResolveSession
from dvrkit.track_items import ItemKey, PlannedItem
from mix_apply_world import BODY, TIMELINE, MixWorld
from mix_fakes import ArrayDecoder, steady

STEADY = ItemLevels(
    measured_s=4.0,
    integrated=-20.0,
    median_momentary=-20.4,
    loudest_momentary=-18.0,
    loudest_at_s=1.0,
    true_peak=-1.0,
)
BURSTY = ItemLevels(
    measured_s=8.0,
    integrated=-16.0,
    median_momentary=-54.0,
    loudest_momentary=-14.0,
    loudest_at_s=7.9,
    true_peak=-0.2,
)
STEADY_LINE = (
    "  A1@0:s01  sound  s01.mov from 0 s for 4 s: integrated -20.0 LUFS, body -20.0 LUFS, "
    "true peak -1.0 dBTP"
)
NO_STREAM = "bed.wav has no audio stream to meter"


@dataclass
class FakeMeter:
    """Answers by file name with levels, or with the text of a LevelError; keeps every window."""

    answers: dict[str, ItemLevels | str]
    asked: list[Window] = field(default_factory=list)

    def measure(self, window: Window) -> ItemLevels:
        self.asked.append(window)
        answer = self.answers[window.path.name]
        if isinstance(answer, str):
            raise LevelError(answer)
        return answer


@dataclass(frozen=True)
class Ran:
    code: int
    out: str
    err: str


def meter(s01: ItemLevels | str = STEADY, bed: ItemLevels | str = BURSTY) -> FakeMeter:
    return FakeMeter({"s01.mov": s01, "bed.wav": bed, "i01.mov": STEADY})


def files() -> ArrayDecoder:
    """Every file of the plans here as a steady sound at a quarter of full scale, 48 kHz."""
    lengths = {"s01.mov": 192000, "bed.wav": 384000, "i01.mov": 96000}
    return ArrayDecoder({name: steady(0.25, samples) for name, samples in lengths.items()})


def no_resolve(project_name: str, open_if_needed: bool = False) -> ResolveSession:
    raise AssertionError(f"dvr-mix reached for Resolve to open {project_name!r}")


def tools(fake: FakeMeter) -> MixTools:
    """The plan's tools, with a Resolve that fails the test if it is ever reached."""
    config = GuardConfig(backup_dir=Path("/nowhere"))
    sources = MixSources(no_resolve, lambda: config, lambda: 0.0, lambda: None, 1.0)
    return MixTools(fake, files(), sources)


def run(tmp_path: Path, fake: FakeMeter, *options: str, plan: ConformPlan | None = None) -> Ran:
    path = tmp_path / "conform_plan.json"
    path.write_text((make_plan() if plan is None else plan).to_json())
    args = build_parser().parse_args(["plan", "--plan", str(path), *options])
    out, err = io.StringIO(), io.StringIO()
    code = execute(args, tools(fake), out, err)
    return Ran(code, out.getvalue(), err.getvalue())


def stereo_plan() -> ConformPlan:
    """The default plan with both files stated as stereo, so the sum can model them."""
    return make_plan(media=(picture_file(audio_channels=2), sound_file(audio_channels=2)))


def windows_of(plan: ConformPlan) -> list[tuple[str, str, bool, str, float, float]]:
    return [
        (
            played.planned.key.label,
            played.planned.role,
            played.planned.muted,
            played.window.path.name,
            played.window.start_s,
            played.window.duration_s,
        )
        for played in played_windows(plan)
    ]


def levels(**changes: Any) -> ItemLevels:  # noqa: ANN401
    fields: dict[str, Any] = {"measured_s": 4.0, "integrated": -20.0, "median_momentary": -20.4}
    return ItemLevels(**{**fields, **changes})


def line_for(s01: ItemLevels, tmp_path: Path) -> str:
    return run(tmp_path, meter(s01=s01)).out.splitlines()[1]


class TestPlayedWindows:
    def test_the_sound_of_a_picture_and_a_stem_are_timed_at_the_timeline_rate(self) -> None:
        assert windows_of(make_plan()) == [
            ("A1@0:s01", "sound", False, "s01.mov", 0.0, 4.0),
            ("A2@0:bed", "stem", False, "bed.wav", 0.0, 8.0),
        ]

    def test_a_window_starts_where_the_plan_reads_its_file(self) -> None:
        plan = make_plan(stems=(bed_stem(source_in=6, source_out=198),))

        assert windows_of(plan)[1][4:] == (0.25, 8.0)

    def test_a_picture_without_sound_has_no_sound_item(self) -> None:
        plan = make_plan(media=(picture_file(has_audio=False), *make_plan().media[1:]))

        assert [label for label, *_ in windows_of(plan)] == ["A2@0:bed"]

    def test_the_sound_an_insert_adds_is_metered_on_its_lane(self) -> None:
        plan = insert_plan(
            inserts=(insert_placement(sound="add", sound_track=3),),
            audio_tracks=(music_track(), insert_lane()),
        )

        assert windows_of(plan)[-1] == ("A3@24:i01", "lane", False, "i01.mov", 0.0, 2.0)

    def test_a_muted_take_is_metered_and_marked(self) -> None:
        plan = make_plan(segments=(shot_segment(muted=True), gap_segment()))

        assert windows_of(plan)[0][:3] == ("A1@0:s01", "sound", True)

    def test_only_a_plan_has_windows(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan"):
            played_windows({"segments": []})  # type: ignore[arg-type]


class TestMeterPlan:
    def test_each_window_is_metered_once_in_key_order(self) -> None:
        fake = meter()

        found = meter_plan(make_plan(), fake)

        assert [window.path.name for window in fake.asked] == ["s01.mov", "bed.wav"]
        assert [item.levels for item in found] == [STEADY, BURSTY]

    def test_an_item_the_meter_cannot_read_is_named_and_the_rest_are_metered(self) -> None:
        found = meter_plan(make_plan(), meter(bed=NO_STREAM))

        assert [(item.levels, item.problem) for item in found] == [
            (STEADY, None),
            (None, NO_STREAM),
        ]

    @pytest.mark.parametrize(
        "changes",
        [{}, {"levels": STEADY, "problem": "x"}],
        ids=["neither", "both"],
    )
    def test_a_metered_item_holds_levels_or_a_problem(self, changes: dict[str, Any]) -> None:
        played = played_windows(make_plan())[0]

        with pytest.raises(ValueError, match="either its levels or its problem"):
            Metered(played, **changes)

    def test_a_played_window_needs_an_item_and_a_window(self) -> None:
        planned = PlannedItem(ItemKey("audio", 1, 0, "s01"), "sound", "shot:s01", 0, 96)

        with pytest.raises(ValueError, match="needs a PlannedItem and a Window"):
            PlayedWindow(planned, (Path("/a.wav"), 0.0, 1.0))  # type: ignore[arg-type]


class TestPage:
    def test_a_steady_take_and_a_bursty_bed_read_as_the_user_sees_them(
        self, tmp_path: Path
    ) -> None:
        ran = run(tmp_path, meter())

        assert ran.out.splitlines() == [
            "Levels over the played windows: 2 sound item(s), 1 bursty, 0 not metered",
            STEADY_LINE,
            "  A2@0:bed  stem  bed.wav from 0 s for 8 s: integrated -16.0 LUFS, body -54.0 LUFS, "
            "true peak -0.2 dBTP; BURSTY: 38.0 LU over the body, loudest -14.0 LUFS ending 7.9 s "
            "into the window",
            TAMING,
        ]
        assert (ran.code, ran.err) == (0, "")

    def test_without_a_burst_the_page_says_nothing_about_taming(self, tmp_path: Path) -> None:
        assert TAMING not in run(tmp_path, meter(bed=STEADY)).out

    def test_a_silent_window_says_so(self, tmp_path: Path) -> None:
        line = line_for(ItemLevels(measured_s=4.0), tmp_path)

        assert line.endswith("for 4 s: no sound above the gate in 4 s")

    @pytest.mark.parametrize(
        ("measured", "named"), [(3.9, False), (3.8, True)], ids=["last-block", "early-end"]
    )
    def test_a_file_that_ends_inside_the_window_is_named(
        self, tmp_path: Path, measured: float, named: bool
    ) -> None:
        line = line_for(levels(measured_s=measured), tmp_path)

        assert line.endswith(f", sound for only {measured:g} s of the window") is named

    def test_the_loudness_range_is_shown_when_the_meter_read_it(self, tmp_path: Path) -> None:
        line = line_for(levels(loudness_range=7.25), tmp_path)

        assert line.endswith("true peak none, LRA 7.2 LU")

    def test_a_muted_take_is_marked_on_its_line(self, tmp_path: Path) -> None:
        plan = make_plan(segments=(shot_segment(muted=True), gap_segment()))

        assert "  A1@0:s01  sound (muted)  s01.mov" in run(tmp_path, meter(), plan=plan).out


class TestCommand:
    def test_an_item_that_was_not_metered_fails_the_run_and_is_named(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(bed=NO_STREAM))

        assert ran.code == 1
        assert ran.out.splitlines()[1:] == [
            STEADY_LINE,
            f"  A2@0:bed  stem  bed.wav from 0 s for 8 s: {NO_STREAM}",
        ]

    def test_json_gives_every_level_and_the_counts(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(bed=NO_STREAM), "--json")

        document = json.loads(ran.out)
        assert document["plan"] == str(tmp_path / "conform_plan.json")
        assert document["counts"] == {"items": 2, "bursty": 0, "not_metered": 1}
        assert document["items"] == [
            {
                "item": "A1@0:s01",
                "role": "sound",
                "muted": False,
                "file": "/work/media/s01.mov",
                "start_s": 0.0,
                "duration_s": 4.0,
                "measured_s": 4.0,
                "integrated": -20.0,
                "median_momentary": -20.4,
                "loudest_momentary": -18.0,
                "loudest_at_s": 1.0,
                "true_peak": -1.0,
                "loudness_range": None,
                "burst_lu": 0.4,
                "bursty": False,
                "body": -20.0,
            },
            {
                "item": "A2@0:bed",
                "role": "stem",
                "muted": False,
                "file": "/work/media/bed.wav",
                "start_s": 0.0,
                "duration_s": 8.0,
                "problem": NO_STREAM,
            },
        ]

    def test_a_plan_that_cannot_be_read_is_refused_and_nothing_is_metered(
        self, tmp_path: Path
    ) -> None:
        fake = meter()
        missing = tmp_path / "gone.json"
        args = build_parser().parse_args(["plan", "--plan", str(missing)])
        err = io.StringIO()

        assert execute(args, tools(fake), io.StringIO(), err) == 2
        assert err.getvalue().startswith("dvr-mix: ")
        assert fake.asked == []

    def test_a_plan_without_sound_items_meters_nothing(self, tmp_path: Path) -> None:
        plan = make_plan(media=(picture_file(has_audio=False),), stems=(), audio_tracks=())

        ran = run(tmp_path, meter(), plan=plan)

        assert (ran.code, ran.out) == (
            0,
            "Levels over the played windows: 0 sound item(s), 0 bursty, 0 not metered\n",
        )

    @pytest.mark.parametrize(
        "argv",
        [["-v", "plan", "--plan", "p.json"], ["plan", "--plan", "p.json", "-v"]],
        ids=["before", "after"],
    )
    def test_verbose_is_taken_on_either_side_of_the_command(self, argv: list[str]) -> None:
        assert build_parser().parse_args(argv).verbose is True

    def test_the_plan_file_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(["plan"])

        assert stopped.value.code == 2
        assert "--plan" in capsys.readouterr().err


class TestGains:
    def test_targets_add_the_gains_under_the_levels(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(), "--target", "takes=-23", "--target", "music=-30")

        assert ran.out.splitlines()[4:] == [
            "Gains toward takes -23 LUFS, music -30 LUFS: 2 item(s), 1 capped",
            "  A1@0:s01  takes: -3.0 dB from a body of -20.0 LUFS",
            "  A2@0:bed  music: +12.0 dB, CAPPED: a body of -54.0 LUFS needs +24.0 dB",
            CAPPED,
        ]
        assert (ran.code, ran.err) == (0, "")

    def test_a_stem_kind_left_out_keeps_its_planned_gain(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(), "--target", "takes=-23")

        assert ran.out.splitlines()[-2:] == [
            "  A1@0:s01  takes: -3.0 dB from a body of -20.0 LUFS",
            "  A2@0:bed  music: the planned gain, -14.0 dB",
        ]
        assert CAPPED not in ran.out

    def test_without_a_target_no_gain_is_proposed(self, tmp_path: Path) -> None:
        page = run(tmp_path, meter()).out
        document = json.loads(run(tmp_path, meter(), "--json").out)

        assert ("Gains" in page, sorted(document)) == (False, ["counts", "items", "plan"])

    def test_json_gives_the_targets_and_every_gain(self, tmp_path: Path) -> None:
        options = ("--json", "--target", "takes=-23", "--target", "music=-30")

        ran = run(tmp_path, meter(bed=NO_STREAM), *options)

        document = json.loads(ran.out)
        assert (ran.code, document["targets"]) == (1, {"takes": -23.0, "music": -30.0})
        assert document["gains"] == [
            {
                "item": "A1@0:s01",
                "group": "takes",
                "decision": "target",
                "gain_db": -3.0,
                "body": -20.0,
                "wanted_db": -3.0,
            },
            {
                "item": "A2@0:bed",
                "group": "music",
                "decision": "unmetered",
                "gain_db": None,
                "body": None,
                "wanted_db": None,
            },
        ]

    @pytest.mark.parametrize("target", ["takes", "song=-23", "takes=-80", "takes=-23,music=-30"])
    def test_a_target_that_cannot_be_used_is_refused_before_anything_is_metered(
        self, tmp_path: Path, target: str
    ) -> None:
        fake = meter()

        ran = run(tmp_path, fake, "--target", target)

        assert (ran.code, ran.out, fake.asked) == (2, "", [])
        assert ran.err.startswith("dvr-mix: ")


class TestFades:
    def test_suggested_fades_follow_the_levels(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(bed=STEADY), "--fades", "suggested")

        assert ran.out.splitlines()[3:] == [
            f"Fades suggested, UNTESTED taste values ({RULE}): 2 item(s)",
            "  A1@0:s01  in 6, out 6 frames",
            "  A2@0:bed  in 6, out 24 frames",
        ]
        assert (ran.code, ran.err) == (0, "")

    def test_fades_come_after_the_gains(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(bed=STEADY), "--fades", "suggested", "--target", "takes=-23")

        assert [line for line in ran.out.splitlines() if not line.startswith(" ")] == [
            "Levels over the played windows: 2 sound item(s), 0 bursty, 0 not metered",
            "Gains toward takes -23 LUFS: 2 item(s), 0 capped",
            f"Fades suggested, UNTESTED taste values ({RULE}): 2 item(s)",
        ]

    @pytest.mark.parametrize("options", [(), ("--fades", "none")], ids=["default", "none"])
    def test_no_fade_is_suggested_unless_asked(self, tmp_path: Path, options: tuple[str]) -> None:
        page = run(tmp_path, meter(), *options).out
        document = json.loads(run(tmp_path, meter(), "--json", *options).out)

        assert ("Fades" in page, "fades" in document) == (False, False)

    def test_json_gives_the_rule_and_every_fade(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(), "--json", "--fades", "suggested")

        assert json.loads(ran.out)["fades"] == {
            "rule": RULE,
            "items": [
                {"item": "A1@0:s01", "fade_in": 6, "fade_out": 6},
                {"item": "A2@0:bed", "fade_in": 6, "fade_out": 24},
            ],
        }

    def test_the_choices_are_none_and_suggested(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(["plan", "--plan", "p.json", "--fades", "reel"])

        assert (FADE_CHOICES, stopped.value.code) == (("none", "suggested"), 2)
        assert "invalid choice: 'reel'" in capsys.readouterr().err


class TestSum:
    def test_the_plan_mix_is_summed_with_its_planned_gains(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(bed=STEADY), "--sum", plan=stereo_plan())

        assert ran.out.splitlines()[3:] == [
            f"Summed mix at 48000 Hz: 2 item(s), 0 not modelled; {EDGES_NOTE}",
            "  A1@0:s01  0.000-4.000 s: -10.5 dBFS RMS",
            "  A2@0:bed  0.000-8.000 s: -13.4 dBFS RMS",
        ]
        assert (ran.code, ran.err) == (0, "")

    def test_the_proposed_gains_and_suggested_fades_go_into_the_sum(self, tmp_path: Path) -> None:
        options = ("--sum", "--target", "music=-30", "--fades", "suggested")

        ran = run(tmp_path, meter(), *options, plan=stereo_plan())

        # The bursty bed is capped at +12 dB, and the fades (6/6 and 6/24 frames) take 0.2 dB and
        # 0.4 dB off the plain sums 0.25 + 1.0 and 1.0 after the take.
        assert ran.out.splitlines()[-2:] == [
            "  A1@0:s01  0.000-4.000 s: 1.7 dBFS RMS",
            "  A2@0:bed  0.000-8.000 s: 0.6 dBFS RMS",
        ]

    def test_a_file_of_unknown_channels_is_named_as_not_modelled(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(), "--sum")

        assert ran.out.splitlines()[-3:] == [
            f"Summed mix at 48000 Hz: 0 item(s), 2 not modelled; {EDGES_NOTE}",
            "  A1@0:s01  not modelled: the channel count of its file or the layout of its track "
            "is unknown",
            "  A2@0:bed  not modelled: the channel count of its file or the layout of its track "
            "is unknown",
        ]
        assert ran.code == 0

    def test_json_gives_every_window_and_what_was_left_out(self, tmp_path: Path) -> None:
        ran = run(tmp_path, meter(bed=STEADY), "--sum", "--json", plan=stereo_plan())

        assert json.loads(ran.out)["sum"] == {
            "rate": 48000,
            "note": EDGES_NOTE,
            "windows": [
                {"item": "A1@0:s01", "start_s": 0.0, "end_s": 4.0, "rms_db": -10.46},
                {"item": "A2@0:bed", "start_s": 0.0, "end_s": 8.0, "rms_db": -13.35},
            ],
            "not_modelled": [],
        }

    def test_without_sum_nothing_is_decoded(self, tmp_path: Path) -> None:
        page = run(tmp_path, meter(), plan=stereo_plan()).out
        document = json.loads(run(tmp_path, meter(), "--json", plan=stereo_plan()).out)

        assert ("Summed" in page, "sum" in document) == (False, False)


@dataclass
class EvenMeter:
    """Every window sounds steady at the world's BODY, except the files named as unreadable."""

    unreadable: frozenset[str] = frozenset()

    def measure(self, window: Window) -> ItemLevels:
        if window.path.name in self.unreadable:
            raise LevelError(f"{window.path.name} has no audio stream to meter")
        return ItemLevels(1.0, integrated=BODY, median_momentary=BODY)


def apply(world: MixWorld, *options: str, fake: EvenMeter | None = None) -> Ran:
    plan = str(world.files.path)
    names = ["--project", world.base.project.name, "--timeline", TIMELINE]
    args = build_parser().parse_args(["apply", "--plan", plan, *names, *options])
    out, err = io.StringIO(), io.StringIO()
    used = MixTools(fake or EvenMeter(), files(), world.sources)
    code = execute(args, used, out, err)
    return Ran(code, out.getvalue(), err.getvalue())


@pytest.fixture
def world(tmp_path: Path) -> MixWorld:
    return MixWorld(tmp_path)


class TestApply:
    def test_the_page_says_what_each_item_was_set_to_and_read_back(self, world: MixWorld) -> None:
        ran = apply(world, "--target", "takes=-23")

        assert ran.code == 0
        assert ran.out.splitlines() == [
            "Mix applied to timeline 'harbour r1 conform' of project 'harbour' toward takes "
            "-23 LUFS: 2 gain(s) and 0 item(s) of fades set",
            "  A1@0:a  target: set +3.0 dB, reads +3.0 dB",
            "  A1@36:b  target: set +3.0 dB, reads +3.0 dB",
            "  A2@5:v  planned: left, reads +0.0 dB",
            "  A3@0:m  planned: left, reads -14.0 dB",
        ]
        assert ran.err == f"dvr-mix: mix record written to {world.folder / 'mix.json'}\n"

    def test_fades_read_back_and_their_untested_notes_are_shown(self, world: MixWorld) -> None:
        ran = apply(world, "--fades", "suggested")

        lines = ran.out.splitlines()
        assert ran.code == 0
        assert lines[1].endswith("fades set in 6, out 6 frames, read in 6, out 6 frames")
        assert f"UNTESTED: {TASTE_FADES}" in lines

    def test_json_gives_the_record_its_file_and_the_problems(self, world: MixWorld) -> None:
        ran = apply(world, "--target", "takes=-23", "--json")

        page = json.loads(ran.out)
        assert (page["version"], page["record_file"], page["problems"], len(page["items"])) == (
            1,
            str(world.folder / "mix.json"),
            [],
            4,
        )

    def test_nothing_to_apply_is_refused_before_resolve_is_reached(self, world: MixWorld) -> None:
        ran = apply(world)

        assert (ran.code, ran.err) == (
            2,
            "dvr-mix: nothing to apply: give a --target or --fades suggested\n",
        )
        assert world.base.connections == []

    def test_a_refused_apply_exits_2_and_changes_nothing(self, world: MixWorld) -> None:
        world.backup.unlink()

        ran = apply(world, "--target", "takes=-23")

        assert ran.code == 2
        assert ran.err.endswith("run dvr-backup first; nothing was changed\n")
        assert world.set_calls() == []

    def test_a_write_that_fails_after_a_change_exits_1(self, world: MixWorld) -> None:
        world.sound(1, 1).ignore.add("AudioVolume")

        ran = apply(world, "--target", "takes=-23")

        assert (ran.code, ran.out) == (1, "")
        assert "1 item(s) had been changed and the project was not saved" in ran.err

    def test_a_problem_after_the_save_is_listed_and_exits_1(self, world: MixWorld) -> None:
        manager = world.base.manager
        save = manager.SaveProject

        def dropping() -> bool:
            world.sound(1, 0).props.pop("AudioVolume")
            return save()

        vars(manager)["SaveProject"] = dropping

        ran = apply(world, "--target", "takes=-23")

        assert ran.code == 1
        assert ran.out.endswith("Problems after the save: 1\n  A1 item at 0 volume\n")

    def test_an_item_that_could_not_be_metered_keeps_its_gain_and_exits_1(
        self, world: MixWorld
    ) -> None:
        unreadable = frozenset({world.files.files["shot:b"].name})

        ran = apply(world, "--target", "takes=-23", fake=EvenMeter(unreadable))

        assert ran.code == 1
        assert "  A1@36:b  unmetered: left, reads +0.0 dB" in ran.out.splitlines()

    def test_a_dialog_that_stays_open_ends_the_script_with_a_notice(self, world: MixWorld) -> None:
        dialog = threading.Event()
        manager = world.base.manager
        save = manager.SaveProject

        def blocked() -> bool:
            dialog.set()
            world.base.stuck.wait(5)
            return save()

        vars(manager)["SaveProject"] = blocked
        world.base.probe = DialogUp(dialog)

        ran = apply(world, "--target", "takes=-23")

        assert world.base.stuck.is_set()
        assert "a dialog stays open in Resolve, so this script ends here" in ran.err

    def test_an_interrupt_says_items_may_be_changed(self, world: MixWorld) -> None:
        def interrupted() -> bool:
            raise KeyboardInterrupt

        vars(world.base.manager)["SaveProject"] = interrupted

        ran = apply(world, "--target", "takes=-23")

        assert ran.code == 130
        assert "interrupted: sound items may already be changed" in ran.err

    def test_the_project_and_the_timeline_are_required(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stopped:
            build_parser().parse_args(["apply", "--plan", "p.json", "--timeline", "t"])

        assert stopped.value.code == 2
        assert "--project" in capsys.readouterr().err


class DialogUp(ScriptedProbe):
    """A dialog probe that sees a dialog once a call into Resolve began to wait on one."""

    def __init__(self, shown: threading.Event) -> None:
        super().__init__()
        self._shown = shown

    def is_open(self) -> bool:
        return self._shown.is_set()
