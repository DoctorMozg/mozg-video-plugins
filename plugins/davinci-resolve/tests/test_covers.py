"""Covers of a delivery folder: the 9:16 JPEG beside each file and Instagram's grid band."""

from __future__ import annotations

import io
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from deliver_platform_world import build_world
from dvrkit.covers import (
    COVER_SIZE,
    CoverError,
    CoverMaker,
    SubjectBox,
    grid_line,
    parse_covers,
    parse_subject_boxes,
)
from dvrkit.deliver_cli import execute_folder
from dvrkit.deliver_cli_args import parse_args
from dvrkit.deliver_folder import FolderDeliverer, FolderRequest
from dvrkit.deliver_platform_model import PlatformReport
from media_files import requires_ffmpeg
from PIL import Image
from test_deliver_cli import MASTER_PATH, StubDeliverer
from test_deliver_folder import VIDEO, StubPlatforms, picture

PLATFORMS = ("youtube_shorts", "instagram_reels", "tiktok")
SIZE = (1080, 1920)
INSIDE = SubjectBox(216, 576, 648, 768)
HIGH = SubjectBox(216, 96, 648, 768)


class TestSubjectBox:
    def test_the_text_form_is_four_pixel_numbers_like_the_ledger_row(self) -> None:
        assert SubjectBox.parse("96,410,576,640") == SubjectBox(96, 410, 576, 640)

    @pytest.mark.parametrize(
        "text", ["1,2,3", "a,b,c,d", "0.1,0.2,0.5,0.6", "0,0,0,5", "-1,0,5,5", ""]
    )
    def test_a_box_that_is_not_four_whole_pixel_numbers_is_refused(self, text: str) -> None:
        with pytest.raises(ValueError, match=r"subject box|X,Y,W,H"):
            SubjectBox.parse(text)

    @pytest.mark.parametrize(
        ("box", "size", "inside"),
        [
            (SubjectBox(0, 240, 1080, 1440), (1080, 1920), True),
            (SubjectBox(0, 239, 1080, 1440), (1080, 1920), False),
            (SubjectBox(0, 240, 1080, 1441), (1080, 1920), False),
            (SubjectBox(216, 576, 648, 768), (1080, 1920), True),
            (SubjectBox(216, 0, 648, 768), (1080, 1920), False),
            # The band is a share of the picture, so a smaller cover scales it.
            (SubjectBox(0, 160, 720, 960), (720, 1280), True),
            (SubjectBox(0, 100, 720, 960), (720, 1280), False),
        ],
    )
    def test_the_grid_band_is_the_central_1440_of_1920_rows_of_the_covers_own_pixels(
        self, box: SubjectBox, size: tuple[int, int], inside: bool
    ) -> None:
        assert box.inside_grid_band(size) is inside

    def test_a_box_reaching_past_the_cover_is_refused(self) -> None:
        with pytest.raises(ValueError, match="outside the cover"):
            SubjectBox(0, 0, 1000, 1000).inside_grid_band((720, 1280))


def model_cover(path: Path, size: str = "768x1376") -> Path:
    """A picture made by ffmpeg at a size a real model returns, a little off 9:16."""
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=s={size}",
            "-frames:v",
            "1",
            str(path),
        ],
        check=True,
    )
    return path


@requires_ffmpeg
class TestCoverTrim:
    def test_a_cover_within_one_percent_is_trimmed_evenly_to_9_16(self, tmp_path: Path) -> None:
        trim = CoverMaker().fit(model_cover(tmp_path / "m.png"))

        assert (trim.left, trim.top, trim.width, trim.height) == (0, 5, 768, 1365)
        assert (
            trim.describe()
            == "trimmed 768x1376 to 768x1365: 0 columns off the left, 0 off the right, "
            "5 rows off the top, 6 off the bottom"
        )

    def test_a_wide_excess_is_trimmed_from_the_sides(self, tmp_path: Path) -> None:
        trim = CoverMaker().fit(picture(tmp_path / "w.png", (545, 960)))

        assert (trim.left, trim.top, trim.width, trim.height) == (2, 0, 540, 960)

    def test_an_exact_cover_has_no_trim(self, tmp_path: Path) -> None:
        trim = CoverMaker().fit(picture(tmp_path / "e.png", (720, 1280)))

        assert trim.describe() is None

    def test_beyond_one_percent_is_refused_with_the_old_message(self, tmp_path: Path) -> None:
        with pytest.raises(CoverError, match="not 9:16: make it again"):
            CoverMaker().fit(picture(tmp_path / "x.png", (768, 1400)))

    def test_the_box_is_shifted_by_the_trim_and_clipped_to_the_picture(
        self, tmp_path: Path
    ) -> None:
        trim = CoverMaker().fit(model_cover(tmp_path / "m.png"))

        assert trim.map_box(SubjectBox(10, 2, 100, 200)) == SubjectBox(10, 0, 100, 197)
        assert trim.map_box(SubjectBox(10, 1300, 100, 76)) == SubjectBox(10, 1295, 100, 70)

    def test_a_box_wholly_in_the_trimmed_rows_is_refused(self, tmp_path: Path) -> None:
        trim = CoverMaker().fit(model_cover(tmp_path / "m.png"))

        with pytest.raises(CoverError, match="trimmed"):
            trim.map_box(SubjectBox(10, 0, 100, 4))

    def test_make_writes_the_1080_by_1920_jpeg(self, tmp_path: Path) -> None:
        out = tmp_path / "out.jpg"

        CoverMaker().make(model_cover(tmp_path / "m.png"), out)

        with Image.open(out) as made:
            assert made.size == COVER_SIZE

    def test_a_delivery_takes_it_names_the_trim_and_judges_the_box_on_the_trimmed_picture(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        cover = model_cover(tmp_path / "m.png")
        # Touches the trimmed rows, sits inside the grid band of the trimmed picture.
        box = SubjectBox(0, 0, 768, 1376)

        report = deliver(covers={"instagram_reels": cover}, boxes={"instagram_reels": box})

        covers = {each.platform: each.cover for each in report.files}  # type: ignore[attr-defined]
        assert [each.ok for each in report.files] == [True, False, True]  # type: ignore[attr-defined]
        assert covers["instagram_reels"].trim.startswith("trimmed 768x1376 to 768x1365")
        assert covers["tiktok"].trim is None

    def test_a_box_inside_the_band_of_the_trimmed_picture_passes(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        cover = model_cover(tmp_path / "m.png")

        report = deliver(
            covers={"instagram_reels": cover},
            boxes={"instagram_reels": SubjectBox(96, 410, 576, 640)},
        )

        assert report.ok  # type: ignore[attr-defined]


class TestParsing:
    def test_a_bare_file_is_the_cover_of_every_platform(self) -> None:
        assert parse_covers(["c.png"]) == {name: Path("c.png") for name in PLATFORMS}

    def test_a_platform_named_wins_over_the_bare_file_in_either_order(self) -> None:
        for tokens in (["c.png", "tiktok=t.png"], ["tiktok=t.png", "c.png"]):
            found = parse_covers(tokens)
            assert found["tiktok"] == Path("t.png")
            assert found["instagram_reels"] == Path("c.png")

    def test_only_the_named_platforms_get_one_when_no_bare_file_is_given(self) -> None:
        assert parse_covers(["tiktok=t.png"]) == {"tiktok": Path("t.png")}

    def test_a_name_that_is_no_platform_stays_a_file_name(self) -> None:
        assert parse_covers(["a=b.png"]) == {name: Path("a=b.png") for name in PLATFORMS}

    @pytest.mark.parametrize("tokens", [["a.png", "b.png"], ["tiktok=a.png", "tiktok=b.png"]])
    def test_a_platform_given_twice_is_refused(self, tokens: list[str]) -> None:
        with pytest.raises(ValueError, match="given"):
            parse_covers(tokens)

    def test_boxes_are_read_the_same_way(self) -> None:
        found = parse_subject_boxes(["instagram_reels=10,20,50,50"])

        assert found == {"instagram_reels": SubjectBox(10, 20, 50, 50)}


class TestCoverMaker:
    def test_a_9_16_picture_becomes_the_1080_by_1920_jpeg(self, tmp_path: Path) -> None:
        source = picture(tmp_path / "in.png", (720, 1280))
        out = tmp_path / "out.jpg"

        CoverMaker().make(source, out)

        with Image.open(out) as made:
            assert (made.format, made.size) == ("JPEG", COVER_SIZE)

    def test_a_picture_with_transparency_is_flattened(self, tmp_path: Path) -> None:
        source = tmp_path / "in.png"
        Image.new("RGBA", (540, 960), (10, 20, 30, 0)).save(source)

        CoverMaker().make(source, tmp_path / "out.jpg")

        with Image.open(tmp_path / "out.jpg") as made:
            assert made.mode == "RGB"

    @pytest.mark.parametrize("size", [(1080, 1080), (768, 1344), (1920, 1080), (1100, 1920)])
    def test_a_picture_that_is_not_9_16_is_refused_and_nothing_is_written(
        self, tmp_path: Path, size: tuple[int, int]
    ) -> None:
        source = picture(tmp_path / "in.png", size)

        with pytest.raises(CoverError, match="not 9:16"):
            CoverMaker().make(source, tmp_path / "out.jpg")

        assert not (tmp_path / "out.jpg").exists()

    def test_a_file_that_is_not_a_picture_is_refused(self, tmp_path: Path) -> None:
        source = tmp_path / "in.png"
        source.write_text("text", encoding="utf-8")

        with pytest.raises(CoverError, match="is not a picture"):
            CoverMaker().check(source)

    def test_a_missing_picture_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(CoverError, match="cover not found"):
            CoverMaker().check(tmp_path / "gone.png")

    def test_an_existing_cover_is_never_overwritten(self, tmp_path: Path) -> None:
        out = tmp_path / "out.jpg"
        out.write_text("earlier", encoding="utf-8")

        with pytest.raises(CoverError, match="refusing to overwrite"):
            CoverMaker().make(picture(tmp_path / "in.png"), out)

        assert out.read_text(encoding="utf-8") == "earlier"


class TestGridLine:
    def test_other_platforms_have_no_grid(self) -> None:
        assert grid_line("tiktok", INSIDE, SIZE) == (None, True)

    def test_instagram_without_a_box_says_unchecked_and_does_not_fail(self) -> None:
        text, ok = grid_line("instagram_reels", None, SIZE)

        assert ok
        assert text == "profile grid band (central 1080x1440) unchecked: no subject box"

    def test_a_box_inside_the_band_is_checked(self) -> None:
        text, ok = grid_line("instagram_reels", INSIDE, SIZE)

        assert ok
        assert text == "profile grid band (central 1080x1440) holds the subject box"

    def test_a_box_outside_the_band_fails(self) -> None:
        text, ok = grid_line("instagram_reels", HIGH, SIZE)

        assert not ok
        assert text is not None
        assert text.startswith("FAILED: the subject box reaches outside")


@pytest.fixture
def good(tmp_path: Path) -> PlatformReport:
    world = build_world(tmp_path / "good")
    world.folder.mkdir()
    return world.deliverer().deliver(world.request(world.master()))


@pytest.fixture
def deliver(tmp_path: Path, good: PlatformReport) -> Callable[..., object]:
    film = tmp_path / "film"
    film.mkdir()

    def run(**changes: object) -> object:
        request = FolderRequest(Path(f"/media/{VIDEO}.mov"), film.resolve(), **changes)  # type: ignore[arg-type]
        return FolderDeliverer(StubPlatforms({"any": good}), StubDeliverer()).deliver(request)

    return run


class TestCoversInTheFolder:
    def test_every_platform_gets_a_jpeg_beside_its_file_made_from_the_frame(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        report = deliver()

        folder = report.folder  # type: ignore[attr-defined]
        for name in PLATFORMS:
            with Image.open(folder / f"{name}_cover.jpg") as made:
                assert made.size == COVER_SIZE

    def test_a_given_picture_is_used_for_its_platform_only(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        red = tmp_path / "red.png"
        Image.new("RGB", (540, 960), (250, 0, 0)).save(red)

        report = deliver(covers={"tiktok": red})

        folder = report.folder  # type: ignore[attr-defined]
        with Image.open(folder / "tiktok_cover.jpg") as tiktok:
            assert tiktok.getpixel((10, 10))[0] > 200
        with Image.open(folder / "youtube_shorts_cover.jpg") as other:
            assert other.getpixel((10, 10))[0] < 100

    def test_a_picture_that_is_not_9_16_is_refused_before_a_folder_is_made(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        square = picture(tmp_path / "square.png", (500, 500))

        with pytest.raises(CoverError, match="not 9:16"):
            deliver(covers={"tiktok": square})

        assert not (tmp_path / "film" / "delivery").exists()

    def test_a_subject_box_outside_the_band_fails_the_instagram_file_only(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        full = picture(tmp_path / "full.png", SIZE)

        report = deliver(covers={"instagram_reels": full}, boxes={"instagram_reels": HIGH})

        assert [each.ok for each in report.files] == [True, False, True]  # type: ignore[attr-defined]

    def test_a_box_in_the_pixels_of_a_smaller_given_cover_is_judged_by_its_share(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        small = picture(tmp_path / "small.png", (720, 1280))

        high = deliver(
            covers={"instagram_reels": small},
            boxes={"instagram_reels": SubjectBox(0, 100, 720, 960)},
        )
        fine = deliver(
            covers={"instagram_reels": small},
            boxes={"instagram_reels": SubjectBox(0, 160, 720, 960)},
        )

        assert [each.ok for each in high.files] == [True, False, True]  # type: ignore[attr-defined]
        assert fine.ok  # type: ignore[attr-defined]

    def test_no_box_leaves_instagram_unchecked_in_the_notes_and_the_run_clean(
        self, deliver: Callable[..., object]
    ) -> None:
        report = deliver()

        text = report.notes.read_text(encoding="utf-8")  # type: ignore[attr-defined]
        assert report.ok  # type: ignore[attr-defined]
        assert (
            "`instagram_reels_cover.jpg`; profile grid band (central 1080x1440) unchecked" in text
        )

    def test_tiktok_names_the_second_of_its_frame_and_the_others_do_not(
        self, deliver: Callable[..., object]
    ) -> None:
        text = deliver(cover_at=2.5).notes.read_text(encoding="utf-8")  # type: ignore[attr-defined]

        assert "- **Cover:** `tiktok_cover.jpg`; frame at 2.5 s" in text
        assert "`youtube_shorts_cover.jpg`;" not in text

    def test_a_given_tiktok_cover_says_the_platform_still_takes_a_frame(
        self, deliver: Callable[..., object], tmp_path: Path
    ) -> None:
        mine = picture(tmp_path / "mine.png", SIZE)

        text = deliver(covers={"tiktok": mine}).notes.read_text(encoding="utf-8")  # type: ignore[attr-defined]

        assert (
            "`tiktok_cover.jpg`; given picture; the platform takes the frame at 1 s of the video"
            in text
        )

    def test_the_default_second_is_the_presets(self, deliver: Callable[..., object]) -> None:
        text = deliver().notes.read_text(encoding="utf-8")  # type: ignore[attr-defined]

        assert "`tiktok_cover.jpg`; frame at 1 s" in text


class TestCoverOptions:
    def test_the_options_reach_the_request(self, tmp_path: Path) -> None:
        film = tmp_path / "film"
        film.mkdir()
        args = parse_args(
            [
                str(MASTER_PATH),
                "--film",
                str(film),
                "--cover",
                "a.png",
                "--cover",
                "tiktok=t.png",
                "--subject-box",
                "instagram_reels=10,20,50,50",
            ]
        )

        assert args.covers["tiktok"] == Path("t.png")
        assert args.covers["instagram_reels"] == Path("a.png")
        assert args.boxes == {"instagram_reels": SubjectBox(10, 20, 50, 50)}

    def test_a_bad_box_is_a_usage_mistake(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            parse_args([str(MASTER_PATH), "--film", str(tmp_path), "--subject-box", "1,2"])

    def test_one_file_profiles_take_one_cover_and_no_box(self) -> None:
        simple = [str(MASTER_PATH), "out.mp4", "--profile", "simple"]

        assert parse_args([*simple, "--cover", "c.png"]).cover == Path("c.png")
        with pytest.raises(SystemExit):
            parse_args([*simple, "--cover", "a.png", "--cover", "b.png"])
        with pytest.raises(SystemExit):
            parse_args([*simple, "--subject-box", "0,0,10,10"])

    def test_the_report_names_each_cover_and_a_failed_grid_ends_with_status_one(
        self, tmp_path: Path, good: PlatformReport
    ) -> None:
        film = tmp_path / "film"
        film.mkdir()
        args = parse_args(
            [
                str(MASTER_PATH),
                "--film",
                str(film),
                "--cover",
                f"instagram_reels={picture(tmp_path / 'full.png', SIZE)}",
                "--subject-box",
                "instagram_reels=216,0,648,768",
            ]
        )
        out, err = io.StringIO(), io.StringIO()
        deliverer = FolderDeliverer(StubPlatforms({"any": good}), StubDeliverer())

        code = execute_folder(args, deliverer, out, err)

        printed = out.getvalue()
        assert code == 1
        assert "cover     tiktok_cover.jpg; frame at 1 s" in printed
        assert (
            "cover     instagram_reels_cover.jpg; FAILED: the subject box reaches outside"
            in printed
        )
        assert "outcome   FAILED" in printed


@requires_ffmpeg
def test_the_run_prints_one_trim_line(tmp_path: Path, good: PlatformReport) -> None:
    film = tmp_path / "film"
    film.mkdir()
    cover = model_cover(tmp_path / "m.png")
    args = parse_args([str(MASTER_PATH), "--film", str(film), "--cover", f"tiktok={cover}"])
    out, err = io.StringIO(), io.StringIO()
    deliverer = FolderDeliverer(StubPlatforms({"any": good}), StubDeliverer())

    execute_folder(args, deliverer, out, err)

    lines = [line for line in out.getvalue().splitlines() if line.startswith("trim ")]
    assert len(lines) == 1
    assert "768x1376 to 768x1365" in lines[0]
