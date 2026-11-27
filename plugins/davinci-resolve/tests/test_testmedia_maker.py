"""Making one clip: staging, the check against its kind, placing, and the ways it can fail."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from dvrkit.cli_io import part_path
from dvrkit.testmedia_facts import PROBE_TIMEOUT_S
from dvrkit.testmedia_files import MIN_FREE_BYTES
from dvrkit.testmedia_kinds import KINDS, ClipError
from dvrkit.testmedia_maker import CLIP_SUFFIX, ClipMaker, ClipMismatchError
from dvrkit.testmedia_recipe import (
    DEFAULT_FONTS,
    FontPaths,
    MissingFontError,
    build_command,
    ffmpeg_timeout,
)
from testmedia_docs import leftovers, probe_clip, requires_render, sealed_folder
from testmedia_fakes import (
    FakePrograms,
    failed,
    plan_for,
    probe_document,
    with_video,
)

LOGGER = "dvrkit.testmedia_maker"
NAMES = [kind.name for kind in KINDS]
PLAIN = plan_for("plain-24n1")
ROOMY = 2 * MIN_FREE_BYTES


@pytest.fixture
def programs(tmp_path: Path) -> FakePrograms:
    return FakePrograms(tmp_path, PLAIN)


@pytest.fixture
def maker(programs: FakePrograms) -> ClipMaker:
    return ClipMaker(run=programs, free_space=lambda folder: ROOMY)


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return tmp_path / "clip.mp4"


def real_maker(fonts: FontPaths = DEFAULT_FONTS) -> ClipMaker:
    """A maker that runs the real programs but does not depend on how full this disk is."""
    return ClipMaker(fonts, free_space=lambda folder: ROOMY)


class TestMakingAClip:
    def test_the_clip_appears_at_the_target_and_nothing_else_is_left(
        self, maker: ClipMaker, target: Path
    ) -> None:
        maker.make(PLAIN, target)

        assert leftovers(target.parent) == ["clip.mp4"]

    def test_making_a_clip_is_logged_with_its_kind_and_scale(
        self, maker: ClipMaker, target: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger=LOGGER)

        maker.make(PLAIN, target)

        assert [record.getMessage() for record in caplog.records] == [
            "making clip.mp4 as plain-24n1, small"
        ]

    def test_ffmpeg_writes_a_staging_file_and_that_same_file_is_checked(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        maker.make(PLAIN, target)

        staging = str(target) + ".part"
        assert programs.programs() == ["ffmpeg", "ffprobe"]
        assert programs.calls[0][-1] == staging
        assert programs.calls[1][-1] == staging

    def test_ffmpeg_gets_the_recipe_of_the_plan(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        maker.make(PLAIN, target)

        assert list(programs.calls[0]) == build_command(PLAIN, part_path(target), DEFAULT_FONTS)

    def test_ffmpeg_draws_in_the_fonts_the_maker_was_given(
        self, programs: FakePrograms, target: Path, tmp_path: Path
    ) -> None:
        bold, regular = tmp_path / "bold.ttf", tmp_path / "regular.ttf"
        bold.write_bytes(b"font")
        regular.write_bytes(b"font")
        fonts = FontPaths(bold, regular)
        maker = ClipMaker(fonts, run=programs, free_space=lambda folder: ROOMY)

        maker.make(PLAIN, target)

        assert list(programs.calls[0]) == build_command(PLAIN, part_path(target), fonts)

    def test_each_program_gets_its_own_time_limit(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        maker.make(PLAIN, target)

        assert [kwargs["timeout"] for kwargs in programs.kwargs] == [
            ffmpeg_timeout(PLAIN),
            PROBE_TIMEOUT_S,
        ]

    def test_the_result_describes_the_file_that_was_placed(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        made = maker.make(PLAIN, target)

        assert made.path == target
        assert made.plan is PLAIN
        assert made.size == len(programs.video_bytes) == target.stat().st_size
        assert made.sha256 == hashlib.sha256(programs.video_bytes).hexdigest()
        assert made.facts.width == PLAIN.size[0]

    def test_a_file_bigger_than_one_read_block_is_hashed_whole(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.video_bytes = bytes(range(256)) * 20_000

        made = maker.make(PLAIN, target)

        assert made.sha256 == hashlib.sha256(programs.video_bytes).hexdigest()
        assert made.size == 5_120_000

    def test_the_damaged_kind_is_cut_to_half_before_it_is_checked(
        self, programs: FakePrograms, target: Path
    ) -> None:
        damaged = plan_for("damaged")
        programs.document = probe_document(damaged)
        seen: list[int] = []
        programs.on_ffprobe = lambda staged: seen.append(staged.stat().st_size)
        maker = ClipMaker(run=programs, free_space=lambda folder: ROOMY)

        made = maker.make(damaged, target)

        assert seen == [2000]
        assert made.size == 2000

    def test_every_other_kind_is_kept_whole(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        assert maker.make(PLAIN, target).size == len(programs.video_bytes)

    @pytest.mark.parametrize(
        "name",
        [
            "a b.mp4",
            "ünï côde — ok.mp4",
            "it's.mp4",
            "x:y.mp4",
            "50%.mp4",
            "[x]{y}.mp4",
            "-dash.mp4",
            "a;b,c.mp4",
            ".hidden.mp4",
            "UPPER.MP4",
            "Mixed.Mp4",
            'quote".mp4',
            "back\\slash.mp4",
        ],
    )
    def test_a_name_with_special_characters_reaches_ffmpeg_as_one_word(
        self, maker: ClipMaker, programs: FakePrograms, tmp_path: Path, name: str
    ) -> None:
        made = maker.make(PLAIN, tmp_path / name)

        assert made.path.name == name
        assert programs.calls[0][-1] == str(tmp_path / name) + ".part"
        assert leftovers(tmp_path) == [name]

    def test_two_clips_into_one_folder_do_not_disturb_each_other(
        self, maker: ClipMaker, tmp_path: Path
    ) -> None:
        first = maker.make(PLAIN, tmp_path / "a.mp4")
        second = maker.make(PLAIN, tmp_path / "b.mp4")

        assert leftovers(tmp_path) == ["a.mp4", "b.mp4"]
        assert first.path != second.path


class TestRefusingATarget:
    def test_an_existing_file_is_never_replaced(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        target.write_bytes(b"precious")

        with pytest.raises(ClipError, match=re.escape(f"refusing to overwrite {target}")):
            maker.make(PLAIN, target)

        assert target.read_bytes() == b"precious"
        assert programs.calls == []

    def test_an_existing_folder_is_refused(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        target.mkdir()

        with pytest.raises(ClipError, match="refusing to overwrite"):
            maker.make(PLAIN, target)

        assert programs.calls == []

    def test_a_link_to_a_file_is_refused_and_the_file_it_points_to_is_untouched(
        self, maker: ClipMaker, tmp_path: Path, target: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere.bin"
        elsewhere.write_bytes(b"keep")
        target.symlink_to(elsewhere)

        with pytest.raises(ClipError, match="refusing to overwrite"):
            maker.make(PLAIN, target)

        assert elsewhere.read_bytes() == b"keep"

    def test_a_dangling_link_counts_as_taken(
        self, maker: ClipMaker, tmp_path: Path, target: Path
    ) -> None:
        target.symlink_to(tmp_path / "nowhere")

        with pytest.raises(ClipError, match="refusing to overwrite"):
            maker.make(PLAIN, target)

        assert target.is_symlink()
        assert not (tmp_path / "nowhere").exists()

    def test_a_staging_file_left_by_someone_else_is_not_overwritten_either(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        staging = part_path(target)
        staging.write_bytes(b"theirs")

        with pytest.raises(ClipError, match=re.escape(f"refusing to overwrite {staging}")):
            maker.make(PLAIN, target)

        assert staging.read_bytes() == b"theirs"
        assert programs.calls == []

    def test_a_missing_folder_is_refused_with_its_name(
        self, maker: ClipMaker, tmp_path: Path
    ) -> None:
        missing = tmp_path / "no" / "such"

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, missing / "clip.mp4")

        assert str(raised.value) == f"the folder of clip.mp4 does not exist: {missing}"

    def test_a_folder_that_is_a_file_is_refused(self, maker: ClipMaker, tmp_path: Path) -> None:
        (tmp_path / "plain").write_bytes(b"")

        with pytest.raises(ClipError, match="does not exist"):
            maker.make(PLAIN, tmp_path / "plain" / "clip.mp4")

    @pytest.mark.parametrize("name", ["clip.mov", "clip", "clip.mp4x", "clip.", "clip.mkv", ".mp4"])
    def test_a_name_that_is_not_an_mp4_name_is_refused(
        self, maker: ClipMaker, programs: FakePrograms, tmp_path: Path, name: str
    ) -> None:
        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, tmp_path / name)

        assert str(raised.value) == (
            f"a clip is an MP4 file, so its name must end in {CLIP_SUFFIX}: {name}"
        )
        assert programs.calls == []

    def test_a_target_taken_during_the_run_is_not_replaced(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.on_ffmpeg = lambda staged: target.write_bytes(b"theirs")  # raced by another run

        with pytest.raises(ClipError, match=re.escape(f"refusing to overwrite {target}")):
            maker.make(PLAIN, target)

        assert leftovers(target.parent) == ["clip.mp4"]
        assert target.read_bytes() == b"theirs"


class TestReadiness:
    def test_a_missing_font_stops_everything_before_a_program_runs(
        self, programs: FakePrograms, tmp_path: Path, target: Path
    ) -> None:
        fonts = FontPaths(tmp_path / "bold.ttf", DEFAULT_FONTS.regular)
        maker = ClipMaker(fonts, programs, lambda folder: ROOMY)

        with pytest.raises(MissingFontError, match=re.escape(str(tmp_path / "bold.ttf"))):
            maker.make(PLAIN, target)

        assert programs.calls == []
        assert leftovers(tmp_path) == []

    def test_the_regular_font_counts_too(self, programs: FakePrograms, tmp_path: Path) -> None:
        maker = ClipMaker(FontPaths(DEFAULT_FONTS.bold, tmp_path / "reg.ttf"), programs)

        with pytest.raises(MissingFontError, match=re.escape("reg.ttf")):
            maker.check_ready(tmp_path)

    def test_the_font_error_is_a_clip_error(self, programs: FakePrograms, tmp_path: Path) -> None:
        maker = ClipMaker(FontPaths(tmp_path / "a", tmp_path / "b"), programs)

        with pytest.raises(ClipError, match="DejaVu Sans"):
            maker.check_ready(tmp_path)

    def test_free_space_is_asked_for_the_folder_of_the_target(
        self, programs: FakePrograms, tmp_path: Path, target: Path
    ) -> None:
        asked: list[Path] = []

        def free(folder: Path) -> int:
            asked.append(folder)
            return ROOMY

        ClipMaker(run=programs, free_space=free).make(PLAIN, target)

        assert asked == [tmp_path]

    def test_exactly_one_gibibyte_free_is_enough(
        self, programs: FakePrograms, target: Path
    ) -> None:
        ClipMaker(run=programs, free_space=lambda folder: MIN_FREE_BYTES).make(PLAIN, target)

        assert target.is_file()

    def test_less_than_one_gibibyte_free_is_refused_before_a_program_runs(
        self, programs: FakePrograms, tmp_path: Path, target: Path
    ) -> None:
        maker = ClipMaker(run=programs, free_space=lambda folder: MIN_FREE_BYTES - 1)

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            f"only 1.00 GiB are free in {tmp_path}; at least 1 GiB is needed"
        )
        assert programs.calls == []
        assert leftovers(tmp_path) == []

    def test_a_disk_that_cannot_be_asked_is_a_clip_error(
        self, programs: FakePrograms, tmp_path: Path, target: Path
    ) -> None:
        def broken(folder: Path) -> int:
            raise PermissionError(13, "Permission denied")

        maker = ClipMaker(run=programs, free_space=broken)

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            f"cannot read the free space of {tmp_path}: [Errno 13] Permission denied"
        )

    def test_a_folder_that_is_not_a_path_is_a_caller_error(self, maker: ClipMaker) -> None:
        with pytest.raises(ValueError, match="folder must be a Path"):
            maker.check_ready("/tmp")  # type: ignore[arg-type]


class TestFailures:
    @pytest.fixture(autouse=True)
    def _nothing_may_stay_behind(self, tmp_path: Path) -> Iterator[None]:
        yield
        assert leftovers(tmp_path) == []

    def test_ffmpeg_failing_says_what_it_wrote_last(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.ffmpeg_error = failed(
            ["ffmpeg"], "Unrecognized option 'x'.\nError splitting the argument list"
        )

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            "ffmpeg could not make clip.mp4: "
            "ffmpeg failed (Unrecognized option 'x'. | Error splitting the argument list)"
        )

    def test_a_very_long_line_of_ffmpeg_is_cut(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.ffmpeg_error = failed(["ffmpeg"], "x" * 100_000)

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert len(str(raised.value)) < 300
        assert str(raised.value).endswith("…")

    def test_ffmpeg_failing_is_logged_as_a_warning_with_the_file(
        self,
        maker: ClipMaker,
        programs: FakePrograms,
        target: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)
        programs.ffmpeg_error = failed(["ffmpeg"], "disk full")

        with pytest.raises(ClipError):
            maker.make(PLAIN, target)

        assert [record.getMessage() for record in caplog.records] == [
            "ffmpeg could not make clip.mp4: ffmpeg failed (disk full)"
        ]

    def test_half_written_staging_bytes_are_removed_when_ffmpeg_fails(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.on_ffmpeg = lambda staged: staged.write_bytes(b"half")
        programs.ffmpeg_error = failed(["ffmpeg"], "disk full")

        with pytest.raises(ClipError, match="disk full"):
            maker.make(PLAIN, target)

    def test_ffmpeg_taking_too_long_says_how_long_it_had(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.ffmpeg_error = subprocess.TimeoutExpired("ffmpeg", 1)

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            f"ffmpeg took longer than {ffmpeg_timeout(PLAIN):g} s to make clip.mp4"
        )

    def test_a_missing_ffmpeg_is_said_to_have_not_run(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.ffmpeg_error = FileNotFoundError(2, "No such file or directory: 'ffmpeg'")

        with pytest.raises(
            ClipError, match=re.escape("ffmpeg could not make clip.mp4: ffmpeg could not run")
        ):
            maker.make(PLAIN, target)

    @pytest.mark.parametrize("writes_file", [False, True], ids=["no file", "empty file"])
    def test_ffmpeg_finishing_without_a_usable_file_is_a_failure(
        self, maker: ClipMaker, programs: FakePrograms, target: Path, writes_file: bool
    ) -> None:
        programs.writes_file = writes_file
        programs.video_bytes = b""

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == "ffmpeg finished but wrote no file for clip.mp4"
        assert programs.programs() == ["ffmpeg"]

    def test_a_file_too_small_to_cut_is_a_failure_for_the_damaged_kind(
        self, programs: FakePrograms, target: Path
    ) -> None:
        programs.video_bytes = b"x"
        maker = ClipMaker(run=programs, free_space=lambda folder: ROOMY)

        with pytest.raises(ClipError, match="too small to damage"):
            maker.make(plan_for("damaged"), target)

    def test_ffprobe_failing_names_the_staging_file_it_could_not_read(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.ffprobe_error = failed(["ffprobe"], "Invalid data found when processing input")

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            "ffprobe could not read clip.mp4.part: "
            "ffprobe failed (Invalid data found when processing input)"
        )

    def test_ffprobe_printing_nonsense_is_a_failure(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.probe_stdout = b"<html>"

        with pytest.raises(ClipError, match="ffprobe printed no usable JSON"):
            maker.make(PLAIN, target)

    def test_a_clip_that_breaks_a_claim_is_a_mismatch_that_names_the_difference(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.document = with_video(probe_document(PLAIN), width=99)

        with pytest.raises(ClipMismatchError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            "clip.mp4 (plain-24n1) breaks its claims: width is 99, expected 144"
        )

    def test_several_differences_are_told_apart_by_semicolons(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.document = with_video(probe_document(PLAIN), width=99, height=2)

        with pytest.raises(ClipMismatchError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            "clip.mp4 (plain-24n1) breaks its claims: "
            "width is 99, expected 144; height is 2, expected 256"
        )

    def test_a_mismatch_is_logged_as_a_warning(
        self,
        maker: ClipMaker,
        programs: FakePrograms,
        target: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.WARNING, logger=LOGGER)
        programs.document = with_video(probe_document(PLAIN), width=99)

        with pytest.raises(ClipMismatchError):
            maker.make(PLAIN, target)

        assert [record.getMessage() for record in caplog.records] == [
            "clip.mp4 breaks its claims: ['width is 99, expected 144']"
        ]

    def test_a_mismatch_is_also_a_plain_clip_error(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.document = with_video(probe_document(PLAIN), width=99)

        with pytest.raises(ClipError):
            maker.make(PLAIN, target)

    def test_a_mismatch_with_many_differences_stays_one_short_line(
        self, maker: ClipMaker, programs: FakePrograms, target: Path
    ) -> None:
        programs.document = with_video(
            probe_document(PLAIN),
            codec_name="x" * 80,
            profile="y" * 80,
            pix_fmt="z" * 80,
            width=1,
            height=2,
        )

        with pytest.raises(ClipMismatchError) as raised:
            maker.make(PLAIN, target)

        assert len(str(raised.value)) == 240
        assert str(raised.value).endswith("…")

    def test_a_filesystem_without_hard_links_is_a_clip_error(
        self, maker: ClipMaker, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_links(source: object, destination: object) -> None:
            raise PermissionError(1, "Operation not permitted")

        monkeypatch.setattr(os, "link", no_links)

        with pytest.raises(ClipError) as raised:
            maker.make(PLAIN, target)

        assert str(raised.value) == (
            f"cannot place the file at {target}: [Errno 1] Operation not permitted"
        )


class TestCallerErrors:
    @pytest.mark.parametrize("plan", [None, "plain-24n1", KINDS[0], 5])
    def test_a_plan_that_is_no_plan_is_refused(
        self, maker: ClipMaker, target: Path, plan: object
    ) -> None:
        with pytest.raises(ValueError, match="plan must be a ClipPlan"):
            maker.make(plan, target)  # type: ignore[arg-type]

    @pytest.mark.parametrize("path", [None, "clip.mp4", b"clip.mp4", 5])
    def test_a_target_that_is_no_path_is_refused(self, maker: ClipMaker, path: object) -> None:
        with pytest.raises(ValueError, match="target must be a Path"):
            maker.make(PLAIN, path)  # type: ignore[arg-type]

    @pytest.mark.parametrize("fonts", [None, "DejaVu", (Path("a"), Path("b"))])
    def test_fonts_that_are_no_font_paths_are_refused(self, fonts: object) -> None:
        with pytest.raises(ValueError, match="fonts must be a FontPaths"):
            ClipMaker(fonts)  # type: ignore[arg-type]


@requires_render
class TestOnRealMedia:
    @pytest.mark.parametrize("name", NAMES)
    def test_every_kind_is_made_checked_and_described(self, tmp_path: Path, name: str) -> None:
        made = real_maker().make(plan_for(name), tmp_path / f"{name}.mp4")
        content = made.path.read_bytes()

        assert leftovers(tmp_path) == [f"{name}.mp4"]
        assert made.size == len(content)
        assert made.sha256 == hashlib.sha256(content).hexdigest()
        assert made.facts.width == plan_for(name).size[0]

    @pytest.mark.parametrize("name", NAMES)
    def test_the_facts_it_reports_match_an_independent_reading(
        self, tmp_path: Path, name: str
    ) -> None:
        made = real_maker().make(plan_for(name), tmp_path / "clip.mp4")
        other = probe_clip(made.path)

        assert made.facts.frames == int(other.video["nb_frames"])
        assert made.facts.decoded_frames == int(other.video["nb_read_frames"])

    def test_a_name_full_of_special_characters_works_with_the_real_ffmpeg(
        self, tmp_path: Path
    ) -> None:
        name = "odd 'name': 50% [x]{y};z,\\w.mp4"

        made = real_maker().make(plan_for("plain-24n1"), tmp_path / name)

        assert leftovers(tmp_path) == [name]
        assert made.facts.frames == 25

    def test_the_same_kind_made_twice_has_the_same_facts(self, tmp_path: Path) -> None:
        first = real_maker().make(plan_for("drift"), tmp_path / "a.mp4")
        second = real_maker().make(plan_for("drift"), tmp_path / "b.mp4")

        assert first.facts == second.facts

    def test_the_damaged_clip_is_smaller_than_the_intact_one(self, tmp_path: Path) -> None:
        whole = real_maker().make(plan_for("plain-24n1"), tmp_path / "whole.mp4")
        cut = real_maker().make(plan_for("damaged"), tmp_path / "cut.mp4")

        assert cut.size < whole.size
        assert cut.facts.decoded_frames < cut.facts.frames

    def test_an_existing_clip_survives_a_second_attempt_byte_for_byte(self, tmp_path: Path) -> None:
        first = real_maker().make(plan_for("plain-24n1"), tmp_path / "clip.mp4")
        before = first.path.read_bytes()

        with pytest.raises(ClipError, match="refusing to overwrite"):
            real_maker().make(plan_for("silent"), tmp_path / "clip.mp4")

        assert first.path.read_bytes() == before
        assert leftovers(tmp_path) == ["clip.mp4"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root writes into any folder")
    def test_a_folder_ffmpeg_cannot_write_into_fails_cleanly(self, tmp_path: Path) -> None:
        with (
            sealed_folder(tmp_path / "sealed") as folder,
            pytest.raises(ClipError, match=re.escape("ffmpeg could not make clip.mp4")),
        ):
            real_maker().make(plan_for("plain-24n1"), folder / "clip.mp4")

        assert leftovers(folder) == []

    def test_a_clip_is_not_made_when_the_disk_check_says_no(self, tmp_path: Path) -> None:
        with pytest.raises(ClipError, match="GiB are free"):
            ClipMaker(free_space=lambda folder: 0).make(
                plan_for("plain-24n1"), tmp_path / "clip.mp4"
            )

        assert leftovers(tmp_path) == []
