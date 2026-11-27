"""Planning a platform delivery: the numbers worked out and everything refused before an encode."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import NamedTuple

import pytest
from deliver_docs import exactly, folder_names, missing_folder, overwrite_refusal
from deliver_platform_docs import PLATFORM, delivery_row, recipe_from, row
from deliver_platform_world import MASTER_SECONDS, PLATFORM_ROWS, World, build_world
from dvrkit.commands import run_with_closed_stdin
from dvrkit.deliver import DEFAULT_TIMEOUTS, DeliveryError, MasterFormatError
from dvrkit.deliver_platform_model import PlatformRequest
from dvrkit.deliver_platform_run import (
    SIZE_ESTIMATE_OVER_CAP,
    DeliveryTools,
    estimate_bytes,
    free_space,
)
from dvrkit.sizes import GIB
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.verify_model import Level
from dvrkit.verify_run import Services

# 10 s at 10M of picture and 192k of sound: (10000 + 192) * 1000 * 10 / 8 bytes.
ESTIMATE = 12_740_000
DURATION_ROW = f"{PLATFORM}.duration_s[S3]"
ACCEPTED_ROWS = (
    row("fps_range", {"min": 30, "max": 60}, "fps"),
    row("width_min", 720, "px"),
    row("width_max", 1920, "px"),
    row("audio_sample_rates", [44100, 48000], "Hz"),
)
ACCEPTED = "30 to 60 fps, width 720 to 1920 px, sound at 44100 or 48000 Hz"
RECIPE_FORMAT = "1080x1920 at 30 fps with 48000 Hz sound"


@pytest.fixture
def world(tmp_path: Path) -> World:
    return build_world(tmp_path)


def refusal(world: World, master: Path, **changes: object) -> pytest.ExceptionInfo[DeliveryError]:
    with pytest.raises(DeliveryError) as caught:
        world.deliverer().plan(world.request(master, **changes))
    return caught


class TestPlanNumbers:
    def test_the_size_is_the_target_rates_over_the_length_of_the_master(self, world: World) -> None:
        plan = world.deliverer().plan(world.request(world.master()))

        assert plan.estimate_bytes == ESTIMATE
        assert plan.master.duration == MASTER_SECONDS
        assert (plan.recipe.video_kbps, plan.recipe.audio_kbps) == (10000, 192)

    def test_the_room_is_what_the_disk_has_and_what_the_user_keeps_free(self, world: World) -> None:
        world.free_bytes = 7 * GIB

        plan = world.deliverer().plan(world.request(world.master(), min_free_gib=1.5))

        assert (plan.free_bytes, plan.reserve_bytes) == (7 * GIB, int(1.5 * GIB))

    def test_a_fraction_of_a_byte_counts_as_a_whole_one(self) -> None:
        assert estimate_bytes(recipe_from(), 1e-6) == 2

    def test_the_space_of_the_folder_of_the_output_is_asked(self, world: World) -> None:
        elsewhere = world.folder / "elsewhere"
        elsewhere.mkdir()

        plan = world.deliverer().plan(world.request(world.master(), out=elsewhere / "o.mp4"))

        assert world.asked_space_of == [elsewhere]
        assert plan.folder == elsewhere

    def test_planning_only_probes_the_master_and_writes_nothing(self, world: World) -> None:
        world.deliverer().plan(world.request(world.master()))

        assert world.ffmpeg.kinds() == ["probe"]
        assert folder_names(world.folder) == ["master.mov"]

    def test_the_plan_carries_the_recipe_the_rows_made(self, world: World) -> None:
        plan = world.deliverer().plan(world.request(world.master()))

        assert plan.recipe == world.recipe
        assert plan.retags is False


class TestPlanWarnings:
    @pytest.mark.parametrize(("cap", "warned"), [(ESTIMATE - 1, True), (ESTIMATE, False)])
    def test_an_estimate_over_the_byte_cap_warns_and_one_at_it_does_not(
        self, tmp_path: Path, cap: int, warned: bool
    ) -> None:
        rows = [*PLATFORM_ROWS[:-1], row("file_size_max", cap, "B")]
        world = build_world(tmp_path, rows)

        plan = world.deliverer().plan(world.request(world.master()))

        assert [warning.code for warning in plan.warnings] == ([SIZE_ESTIMATE_OVER_CAP] * warned)

    def test_the_warning_gives_both_sizes_and_the_pages_of_the_cap(self, tmp_path: Path) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS[:-1], row("file_size_max", 5, "MB")])

        (warning,) = world.deliverer().plan(world.request(world.master())).warnings

        assert (warning.level, warning.measured, warning.wanted) == (
            Level.WARN,
            ESTIMATE,
            5_000_000,
        )
        assert warning.sources == ("S3",)
        assert warning.message == (
            f"at the target rates the file would be about 12.74 MB, over the 5 MB {PLATFORM} "
            "takes; the encode may still come in under it"
        )

    def test_a_platform_that_states_no_cap_never_warns(self, tmp_path: Path) -> None:
        world = build_world(tmp_path, PLATFORM_ROWS[:-1])

        assert world.deliverer().plan(world.request(world.master())).warnings == ()


class TestDuration:
    @pytest.mark.parametrize("seconds", [3.0, 900.0])
    def test_the_ends_of_the_allowed_range_are_accepted(self, world: World, seconds: float) -> None:
        plan = world.deliverer().plan(world.request(world.master(duration=seconds)))

        assert plan.master.duration == seconds

    @pytest.mark.parametrize("seconds", [2.99, 900.01])
    def test_a_master_outside_the_range_is_refused_with_the_platforms_numbers(
        self, world: World, seconds: float
    ) -> None:
        caught = refusal(world, world.master(duration=seconds))

        assert str(caught.value) == (
            f"the master is {seconds:.2f} s long, but {PLATFORM} takes 3 to 900 s ({DURATION_ROW})"
        )
        assert world.ffmpeg.commands("encode") == []

    def test_a_refusal_lists_every_row_behind_the_range(self, tmp_path: Path) -> None:
        stricter = row("duration_s", {"min": 5, "max": 600}, "s", "S9")
        world = build_world(tmp_path, [*PLATFORM_ROWS, stricter])

        caught = refusal(world, world.master(duration=4.0))

        assert str(caught.value) == (
            f"the master is 4.00 s long, but {PLATFORM} takes 5 to 600 s "
            f"({DURATION_ROW}, {PLATFORM}.duration_s[S9])"
        )

    def test_a_platform_without_a_duration_row_takes_the_masters_length(
        self, tmp_path: Path
    ) -> None:
        world = build_world(
            tmp_path, PLATFORM_ROWS[:2], [delivery_row("duration_s", {"max": 5}, "s")]
        )

        caught = refusal(world, world.master(duration=6.0))

        assert "takes up to 5 s (delivery.duration_s[S30])" in str(caught.value)


class TestMasterFormat:
    @pytest.mark.parametrize(
        ("changes", "found"),
        [
            ({"width": 720, "height": 1280}, "720x1280 at 30.00 fps"),
            ({"fps": 25.0}, "1080x1920 at 25.00 fps"),
        ],
    )
    def test_a_master_of_another_picture_names_what_the_platform_itself_takes(
        self, tmp_path: Path, changes: dict[str, object], found: str
    ) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS, *ACCEPTED_ROWS])

        with pytest.raises(MasterFormatError) as caught:
            world.deliverer().plan(world.request(world.master(**changes)))

        assert str(caught.value) == (
            f"master is {found}, expected 1080x1920 at 30: check the timeline and render "
            f"settings in Resolve; {PLATFORM} itself takes {ACCEPTED}, "
            f"but this recipe delivers only {RECIPE_FORMAT}"
        )

    def test_a_master_with_other_sound_is_refused_the_same_way(self, tmp_path: Path) -> None:
        world = build_world(tmp_path, [*PLATFORM_ROWS, *ACCEPTED_ROWS])

        with pytest.raises(MasterFormatError) as caught:
            world.deliverer().plan(world.request(world.master(sample_rate=44100)))

        assert str(caught.value) == (
            "master sound is 44100 Hz with 2 channels, expected 48000 Hz with 2: check the "
            f"audio render settings in Resolve; {PLATFORM} itself takes {ACCEPTED}, "
            f"but this recipe delivers only {RECIPE_FORMAT}"
        )

    def test_a_preset_that_states_no_format_says_so(self, world: World) -> None:
        with pytest.raises(MasterFormatError, match=r"itself takes no frame rate, size or sound"):
            world.deliverer().plan(world.request(world.master(fps=24.0)))

    def test_a_master_that_is_not_there_is_refused_by_name(self, world: World) -> None:
        gone = world.folder / "gone.mov"

        caught = refusal(world, gone)

        assert str(caught.value) == f"master not found: {gone}"
        assert world.ffmpeg.calls == []


class TestTargets:
    def test_an_output_that_exists_is_refused_and_left_as_it_is(self, world: World) -> None:
        world.out.write_bytes(b"precious")

        caught = refusal(world, world.master())

        assert str(caught.value) == overwrite_refusal(world.out)
        assert world.out.read_bytes() == b"precious"

    def test_a_cover_that_exists_is_refused(self, world: World) -> None:
        world.cover.write_bytes(b"precious")

        caught = refusal(world, world.master())

        assert str(caught.value) == overwrite_refusal(world.cover)

    def test_a_dangling_link_in_place_of_the_output_is_refused(self, world: World) -> None:
        world.out.symlink_to(world.folder / "nowhere")

        caught = refusal(world, world.master())

        assert str(caught.value) == overwrite_refusal(world.out)

    def test_an_output_in_a_missing_folder_is_refused(self, world: World) -> None:
        out = world.folder / "missing" / "out.mp4"

        caught = refusal(world, world.master(), out=out)

        assert str(caught.value) == missing_folder(out)

    @pytest.mark.parametrize("name", ["out", "cover"])
    def test_nothing_is_encoded_or_written_after_a_refusal(self, world: World, name: str) -> None:
        {"out": world.out, "cover": world.cover}[name].write_bytes(b"x")
        before = folder_names(world.folder)

        refusal(world, world.master())

        assert world.ffmpeg.commands("encode") == []
        assert folder_names(world.folder) == sorted([*before, "master.mov"])


class TestWhatIsRefusedFirst:
    def test_a_master_of_another_format_comes_before_an_output_that_exists(
        self, world: World
    ) -> None:
        world.out.write_bytes(b"x")

        with pytest.raises(MasterFormatError):
            world.deliverer().plan(world.request(world.master(fps=24.0)))

    def test_an_output_that_exists_comes_before_a_master_of_the_wrong_length(
        self, world: World
    ) -> None:
        world.out.write_bytes(b"x")

        caught = refusal(world, world.master(duration=1.0))

        assert str(caught.value) == overwrite_refusal(world.out)


class Usage(NamedTuple):
    total: int
    used: int
    free: int


class TestDisk:
    def test_the_file_and_the_reserve_must_both_fit(self, world: World) -> None:
        world.free_bytes = ESTIMATE + 2 * GIB - 1

        caught = refusal(world, world.master())

        assert str(caught.value) == (
            f"only 2.16 GB are free in {world.folder}: the file needs about 12.74 MB and "
            "2 GiB must stay free (--min-free-gib)"
        )
        assert world.ffmpeg.commands("encode") == []

    def test_exactly_enough_room_is_enough(self, world: World) -> None:
        world.free_bytes = ESTIMATE + 2 * GIB

        plan = world.deliverer().plan(world.request(world.master()))

        assert plan.free_bytes == world.free_bytes

    def test_asking_for_no_reserve_leaves_only_the_file_to_fit(self, world: World) -> None:
        world.free_bytes = ESTIMATE

        plan = world.deliverer().plan(world.request(world.master(), min_free_gib=0))

        assert plan.reserve_bytes == 0

    def test_a_reserve_bigger_than_the_disk_refuses_and_names_the_figure_asked_for(
        self, world: World
    ) -> None:
        world.free_bytes = 50 * GIB

        caught = refusal(world, world.master(), min_free_gib=90)

        assert "and 90 GiB must stay free (--min-free-gib)" in str(caught.value)

    def test_a_disk_that_cannot_be_read_is_refused_with_the_reason(self, world: World) -> None:
        world.free_bytes = OSError("Input/output error")

        caught = refusal(world, world.master())

        assert str(caught.value) == (
            f"cannot read the free space of {world.folder}: Input/output error"
        )
        assert world.ffmpeg.commands("encode") == []

    def test_the_real_reader_answers_for_a_folder_that_exists(self, tmp_path: Path) -> None:
        assert free_space(tmp_path) > 0

    def test_the_real_reader_gives_the_free_part_of_the_filesystem_of_the_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[Path] = []

        def usage(folder: Path) -> Usage:
            asked.append(folder)
            return Usage(total=100, used=60, free=40)

        monkeypatch.setattr(shutil, "disk_usage", usage)

        assert free_space(tmp_path) == 40
        assert asked == [tmp_path]


class TestSpecRefusals:
    def test_a_floor_above_the_cap_is_refused_before_anything_is_probed(
        self, tmp_path: Path
    ) -> None:
        rows = [row("video_bitrate_min", 12, "Mbps"), row("video_bitrate_max", 8, "Mbps")]
        world = build_world(tmp_path, rows, valid_recipe=False)

        with pytest.raises(DeliveryError, match="no rate satisfies both"):
            world.deliverer().plan(world.request(world.master()))

        assert world.ffmpeg.calls == []

    @pytest.mark.parametrize(
        ("platform", "complaint"),
        [
            ("myspace", "unknown platform 'myspace'; known: instagram_reels"),
            ("master", "unknown platform 'master'; known: instagram_reels"),
        ],
    )
    def test_a_name_that_is_no_platform_lists_the_known_ones(
        self, world: World, platform: str, complaint: str
    ) -> None:
        with pytest.raises(PlatformSpecsError, match=f"^{re.escape(complaint)}"):
            world.deliverer().plan(world.request(world.master(), platform=platform))

        assert world.ffmpeg.calls == []


class TestRequest:
    def test_it_keeps_what_it_was_given_and_makes_the_numbers_floats(self) -> None:
        request = PlatformRequest(
            Path("m.mov"), Path("o.mp4"), Path("c.png"), "tiktok", cover_at=1, min_free_gib=3
        )

        assert (request.cover_at, request.min_free_gib) == (1.0, 3.0)
        assert isinstance(request.cover_at, float)
        assert isinstance(request.min_free_gib, float)

    def test_by_default_the_cover_time_is_left_to_the_spec_and_two_gib_are_kept(self) -> None:
        request = PlatformRequest(Path("m.mov"), Path("o.mp4"), Path("c.png"), "tiktok")

        assert (request.cover_at, request.min_free_gib, request.reserve_bytes) == (
            None,
            2.0,
            2 * GIB,
        )

    def test_the_reserve_is_a_whole_number_of_bytes_rounded_up(self) -> None:
        request = PlatformRequest(
            Path("m.mov"), Path("o.mp4"), Path("c.png"), "tiktok", min_free_gib=1e-9
        )

        assert request.reserve_bytes == 2
        assert isinstance(request.reserve_bytes, int)

    @pytest.mark.parametrize(
        ("changes", "complaint"),
        [
            ({"master": "m.mov"}, "master must be a Path, got 'm.mov'"),
            ({"out": None}, "out must be a Path, got None"),
            ({"cover": 3}, "cover must be a Path, got 3"),
            ({"platform": ""}, "platform must be a non-empty text, got ''"),
            ({"platform": None}, "platform must be a non-empty text, got None"),
            ({"cover_at": -0.5}, "cover time must be a number, 0 or more, got -0.5"),
            ({"cover_at": float("nan")}, "cover time must be a number, 0 or more, got nan"),
            (
                {"min_free_gib": -1},
                "the space to keep free in GiB must be a number, 0 or more, got -1",
            ),
            (
                {"min_free_gib": True},
                "the space to keep free in GiB must be a number, 0 or more, got True",
            ),
        ],
    )
    def test_a_bad_value_is_refused_by_name(
        self, changes: dict[str, object], complaint: str
    ) -> None:
        good: dict[str, object] = {
            "master": Path("m.mov"),
            "out": Path("o.mp4"),
            "cover": Path("c.png"),
            "platform": "tiktok",
        }

        with pytest.raises(ValueError, match=exactly(complaint)):
            PlatformRequest(**{**good, **changes})  # type: ignore[arg-type]

    def test_a_request_cannot_be_changed(self) -> None:
        request = PlatformRequest(Path("m.mov"), Path("o.mp4"), Path("c.png"), "tiktok")

        with pytest.raises(AttributeError):
            request.platform = "x"  # type: ignore[misc]


class TestDefaultTools:
    def test_without_tools_a_delivery_runs_the_real_programs_on_the_real_disk(self) -> None:
        tools = DeliveryTools()

        assert tools.run is run_with_closed_stdin
        assert tools.timeouts is DEFAULT_TIMEOUTS
        assert tools.free_bytes is free_space
        assert tools.services == Services()
