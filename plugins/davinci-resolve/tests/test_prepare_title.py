"""Title cards: the text set in the house look on black, encoded as H.264 4:2:0 under silence."""

from __future__ import annotations

import hashlib
import math
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit import prepare_rules
from dvrkit.cli_io import claim
from dvrkit.prepare_apply import Applier
from dvrkit.prepare_estimate import estimate_bytes
from dvrkit.prepare_ffmpeg import Conversion, FfmpegConverter, build_argv
from dvrkit.prepare_io import Sha256Hasher
from dvrkit.prepare_model import Made, Recipe
from dvrkit.prepare_plan import Planner, PlanSettings
from dvrkit.prepare_rules import Job, PrepareRules
from dvrkit.prepare_select import Candidate, Selection
from dvrkit.prepare_title import title_filter, title_lines, title_source
from dvrkit.prepare_verify import Verifier
from dvrkit.probe import MediaFacts, MediaProber
from dvrkit.testmedia_recipe import DEFAULT_FONTS, TITLE_COLOUR, FontPaths, TextLine
from media_files import requires_ffmpeg
from prepare_docs import FPS, RATE, fine_clip
from prepare_fakes import Rig
from prepare_media import probe
from prepare_verify_docs import in_picture
from test_prepare_made import FRAMES, SAMPLES, made_recipe

PORTRAIT = (1080, 1920)
# The house size for a portrait card: 0.075 of the width, and lines 1.2 of that apart.
FONT_PX = 81
STEP = 97
TITLE = Made("title", FRAMES, text="Day one", size=PORTRAIT)
CARD = made_recipe(TITLE)
MANIFEST = Path("/films/manifest.json")


def line(text: str, y: int, size: int = FONT_PX) -> TextLine:
    return TextLine(text, True, size, y, TITLE_COLOUR, 1.0)


def card(text: str) -> Made:
    return Made("title", FRAMES, text=text, size=PORTRAIT)


class TestLines:
    def test_a_short_title_is_one_line_in_the_middle_of_the_card(self) -> None:
        assert title_lines("Day one", PORTRAIT) == (line("Day one", round((1920 - STEP) / 2)),)

    def test_each_line_of_the_text_starts_a_line_and_blank_ones_are_dropped(self) -> None:
        lines = title_lines("Day one\n\n  \nThe gym", PORTRAIT)

        assert [(each.text, each.y) for each in lines] == [("Day one", 863), ("The gym", 960)]

    def test_a_line_wider_than_the_card_is_wrapped_inside_its_middle(self) -> None:
        text = "The first morning of a hundred in a row at the old gym"

        lines = title_lines(text, PORTRAIT)

        assert " ".join(each.text for each in lines) == text
        assert max(len(each.text) for each in lines) <= int(0.8 * 1080 // (FONT_PX * 0.66))
        assert len(lines) > 1

    def test_a_text_too_tall_for_the_card_is_set_smaller(self) -> None:
        lines = title_lines(" ".join(["word"] * 300), PORTRAIT)

        assert lines[0].size < FONT_PX
        assert lines[-1].y + lines[0].size <= 1920

    @pytest.mark.parametrize(
        ("text", "drawn"),
        [
            pytest.param("Day\tone", "Day one", id="tab"),
            pytest.param("Day​one", "Day one", id="zero-width"),
            pytest.param("День первый", "День первый", id="cyrillic"),
        ],
    )
    def test_a_character_that_cannot_be_drawn_is_a_space(self, text: str, drawn: str) -> None:
        assert [each.text for each in title_lines(text, PORTRAIT)] == [drawn]

    @pytest.mark.parametrize(
        ("text", "size", "message"),
        [
            pytest.param("  ", PORTRAIT, "text must be a non-empty text", id="blank"),
            pytest.param("​", PORTRAIT, "a text that is not blank", id="nothing-drawn"),
            pytest.param("word " * 400, (16, 16), "does not fit a 16x16 card", id="too-long"),
            pytest.param("Day", (0, 16), "size must be two whole numbers", id="no-size"),
        ],
    )
    def test_a_title_that_cannot_be_set_is_refused(
        self, text: str, size: tuple[int, int], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            title_lines(text, size)


class TestCommand:
    def test_the_card_is_drawn_on_black_at_the_clip_rate(self) -> None:
        assert title_source(TITLE, FPS) == "color=c=black:s=1080x1920:r=24/1"

    def test_each_line_is_one_drawtext_in_the_bold_house_font_then_4_2_0(self) -> None:
        drawn = title_filter(card("Day one\nThe gym")).split(",drawtext=")

        assert len(drawn) == 2
        assert all(str(DEFAULT_FONTS.bold) in each for each in drawn)
        assert drawn[-1].endswith(",format=yuv420p")

    def test_an_apostrophe_and_a_colon_reach_drawtext_escaped(self) -> None:
        assert r"text=It\\\'s 5\\:00:" in title_filter(card("It's 5:00"))

    @pytest.mark.parametrize(
        "made",
        [Made("loop", FRAMES), Made("freeze", FRAMES, until_frame=3)],
        ids=["loop", "freeze"],
    )
    def test_only_a_made_title_is_drawn(self, made: Made) -> None:
        with pytest.raises(ValueError, match="drawn for a made title"):
            title_filter(made)

    def test_the_command_reads_no_source_and_encodes_the_frames_asked_for(self) -> None:
        argv = build_argv(Conversion(MANIFEST, Path("/out/t1.mov.part"), CARD))

        assert str(MANIFEST) not in argv
        assert argv[5:14] == [
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=1080x1920:r=24/1",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-map",
        ]
        frames = argv.index("-frames:v")
        assert argv[frames : frames + 6] == [
            "-frames:v",
            "12",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        ]


def brightest(path: Path) -> int:
    """The brightest luma of the first frame, so a card with text tells itself from black."""
    argv = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-frames:v", "1"]
    argv += ["-f", "rawvideo", "-pix_fmt", "gray", "-"]
    return max(subprocess.run(argv, capture_output=True, timeout=60, check=True).stdout)


@pytest.fixture(scope="module")
def made_card(tmp_path_factory: pytest.TempPathFactory) -> MediaFacts:
    part = tmp_path_factory.mktemp("card") / "t1.mov.part"
    claim(part)
    recipe = made_recipe(Made("title", FRAMES, text="It's день 1: the gym", size=(180, 320)))
    FfmpegConverter().convert(Conversion(MANIFEST, part, recipe))
    return probe(part)


@requires_ffmpeg
class TestMadeCard:
    def test_the_card_is_h264_in_4_2_0_of_the_size_and_frames_asked_for(
        self, made_card: MediaFacts
    ) -> None:
        video = made_card.video

        assert video is not None
        assert (video.codec, video.pix_fmt, video.width, video.height, video.frames) == (
            "h264",
            "yuv420p",
            180,
            320,
            FRAMES,
        )

    def test_the_card_carries_stereo_silence_as_long_as_its_picture(
        self, made_card: MediaFacts
    ) -> None:
        sound = made_card.audio

        assert sound is not None
        assert (sound.codec, sound.channels, sound.duration_s) == ("pcm_s24le", 2, 0.5)

    def test_the_text_is_drawn(self, made_card: MediaFacts) -> None:
        assert brightest(made_card.path) > 200

    def test_the_card_keeps_its_promises_with_no_source_to_compare(
        self, made_card: MediaFacts
    ) -> None:
        recipe = made_recipe(Made("title", FRAMES, text="It's день 1: the gym", size=(180, 320)))

        assert Verifier().verify(None, recipe, made_card) == ()

    @pytest.mark.parametrize(
        ("changes", "code"),
        [
            pytest.param({"codec": "prores"}, "prepared_picture", id="codec"),
            pytest.param({"pix_fmt": "yuv422p"}, "prepared_picture", id="pix-fmt"),
            pytest.param({"width": 182}, "prepared_size", id="size"),
            pytest.param({"frames": FRAMES + 1}, "prepared_frames", id="frames"),
        ],
    )
    def test_a_card_that_breaks_a_promise_fails(
        self, made_card: MediaFacts, changes: dict[str, object], code: str
    ) -> None:
        recipe = made_recipe(Made("title", FRAMES, text="It's день 1: the gym", size=(180, 320)))

        found = Verifier().verify(None, recipe, in_picture(made_card, **changes))

        assert [(each.level, each.code) for each in found] == [("fail", code)]


class TestNoSource:
    @pytest.mark.parametrize(
        ("before", "recipe"),
        [
            pytest.param(None, made_recipe(Made("loop", FRAMES)), id="loop-without-source"),
            pytest.param(fine_clip(), CARD, id="title-with-source"),
        ],
    )
    def test_only_a_title_card_is_checked_without_a_source(
        self, before: MediaFacts | None, recipe: Recipe
    ) -> None:
        with pytest.raises(ValueError, match="only a title card, is checked without a source"):
            Verifier().verify(before, recipe, fine_clip())

    def test_a_title_card_is_estimated_by_its_size_and_frames(self) -> None:
        picture = 0.011 * 1080 * 1920 * FRAMES / 8

        assert estimate_bytes(None, CARD) == math.ceil((picture + 3 * 2 * SAMPLES) * 1.1)

    def test_nothing_else_is_estimated_without_a_source(self) -> None:
        with pytest.raises(ValueError, match="only a title card is estimated"):
            estimate_bytes(None, made_recipe(Made("loop", FRAMES)))

    def test_a_made_clip_is_estimated_by_its_frames_however_big_its_source(self) -> None:
        held = made_recipe(Made("freeze", FRAMES, until_frame=3))
        picture = 4.7 * 1920 * 1080 * FRAMES / 8

        estimate = estimate_bytes(fine_clip(size_bytes=10**10), held)

        assert estimate == math.ceil((picture + 3 * 2 * SAMPLES) * 1.1)


CARD_JOB = Job("shot", RATE, origin="title", made=TITLE, fps=FPS)


class TestCardJudged:
    def test_a_title_is_drawn_as_an_h264_card_under_stereo_silence(self) -> None:
        judgement = PrepareRules().card(CARD_JOB)

        assert (judgement.outcome, judgement.recipe) == ("prepare", CARD)
        assert [(each.code, each.reasons) for each in judgement.actions] == [
            ("silence_add", ("no_audio",)),
            ("title_card", ("title_shot",)),
        ]
        assert judgement.actions[1].detail == (
            "1 line(s) of DejaVu Sans Bold on black, 1080x1920, 12 frames at 24/1 fps, H.264 4:2:0"
        )

    def test_a_text_that_does_not_fit_is_refused(self) -> None:
        job = replace(CARD_JOB, made=Made("title", FRAMES, text="word " * 400, size=(16, 16)))

        judgement = PrepareRules().card(job)

        assert (judgement.outcome, judgement.reason_code) == ("refused", "title_fit")

    def test_a_missing_font_is_refused_before_ffmpeg_runs(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gone = FontPaths(bold=tmp_path / "bold.ttf", regular=tmp_path / "regular.ttf")
        monkeypatch.setattr(prepare_rules, "DEFAULT_FONTS", gone)

        judgement = PrepareRules().card(CARD_JOB)

        assert (judgement.outcome, judgement.reason_code) == ("refused", "title_font")
        assert str(tmp_path / "bold.ttf") in str(judgement.reason)

    def test_a_card_is_asked_of_a_made_title_only(self) -> None:
        job = Job("shot", RATE, made=Made("loop", FRAMES), fps=FPS)

        with pytest.raises(ValueError, match="drawn for a made title"):
            PrepareRules().card(job)

    def test_a_title_is_never_judged_from_a_file(self) -> None:
        with pytest.raises(ValueError, match="drawn, not judged from a file"):
            PrepareRules().judge(fine_clip(), CARD_JOB)


def manifest_file(folder: Path) -> Path:
    path = folder / "manifest.json"
    path.write_text('{"title": "a manifest stands in for the source of a card"}', "utf-8")
    return path


class TestCardPlanned:
    def test_the_manifest_is_the_source_hashed_and_never_probed(self, tmp_path: Path) -> None:
        rig = Rig(tmp_path / "out")
        source = manifest_file(tmp_path)

        card = Candidate("t1", "shot", source, origin="title", made=TITLE)

        (item,) = rig.plan(card, fps=FPS).items

        assert (item.outcome, item.recipe, item.target) == ("prepare", CARD, rig.out / "t1.mov")
        assert (item.facts, item.source.size) == (None, source.stat().st_size)
        assert item.source.sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
        assert item.estimated_bytes == estimate_bytes(None, CARD)
        assert rig.prober.calls == []

    def test_a_manifest_that_cannot_be_read_refuses_the_card(self, tmp_path: Path) -> None:
        rig = Rig(tmp_path / "out")
        missing = Candidate("t1", "shot", tmp_path / "gone.json", origin="title", made=TITLE)

        (item,) = rig.plan(missing, fps=FPS).items

        assert (item.outcome, item.reason_code) == ("refused", "unreadable")


@requires_ffmpeg
class TestCardApplied:
    def test_a_card_is_made_checked_and_reported_with_no_facts_before(self, tmp_path: Path) -> None:
        candidate = Candidate("t1", "shot", manifest_file(tmp_path), origin="title", made=TITLE)
        selection = Selection(candidates=(candidate,), fps=FPS)
        settings = PlanSettings(tmp_path / "out")
        plan = Planner(MediaProber(), Sha256Hasher()).plan(selection, settings)

        report = Applier(MediaProber(), Sha256Hasher(), FfmpegConverter()).apply(plan)

        (item,) = report.items
        assert (item.status, item.facts_before, item.findings) == ("prepared", None, ())
        assert item.prepared == tmp_path / "out" / "t1.mov"
        assert probe(tmp_path / "out" / "t1.mov").video is not None
