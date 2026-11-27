"""Made clips: a still looped and one frame held, from the recipe through ffmpeg to the check."""

from __future__ import annotations

import math
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit.cli_io import claim
from dvrkit.prepare_estimate import estimate_bytes
from dvrkit.prepare_ffmpeg import Conversion, FfmpegConverter, build_argv, timeout_for
from dvrkit.prepare_model import Made, Recipe
from dvrkit.prepare_rules import Job, PrepareRules
from dvrkit.prepare_select import Candidate
from dvrkit.prepare_verify import Verifier
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import Expectation, QcFinding
from media_files import ClipSpec, make_clip, requires_ffmpeg
from prepare_docs import CLIPS, FPS, RATE, fine_clip
from prepare_fakes import Rig
from prepare_media import ffmpeg, probe
from prepare_verify_docs import in_picture
from probe_docs import healthy_media, healthy_video

# Half a second at 24 fps, and its sound to the sample at 48 kHz.
FRAMES = 12
SAMPLES = 24000
BT709 = ("bt709", "bt709", "bt709")


def made_recipe(made: Made, **changes: Any) -> Recipe:  # noqa: ANN401
    fields: dict[str, Any] = {
        "container": "mov",
        "video": "h264" if made.kind == "title" else "prores",
        "audio": "silence",
        "audio_rate": RATE,
        "audio_channels": 2,
        "audio_samples": SAMPLES,
        "fps": FPS,
        "made": made,
    }
    return Recipe(**{**fields, **changes})


LOOP = made_recipe(Made("loop", FRAMES))
# What ffprobe reads of a PNG: one picture, a default rate of 25 and no length.
PNG = healthy_media(
    path=CLIPS / "s1.png",
    kind="image",
    size_bytes=1000,
    duration_s=None,
    audio=None,
    audio_streams=0,
    video=healthy_video(
        codec="png",
        width=65,
        height=37,
        pix_fmt="rgb24",
        frames=None,
        duration_s=None,
        r_frame_rate=Rate(25, 1),
        avg_frame_rate=Rate(25, 1),
    ),
)
STILL_JOB = Job("shot", RATE, origin="still", made=Made("loop", FRAMES), fps=FPS)
FREEZE = made_recipe(Made("freeze", FRAMES, until_frame=31))


def argv_of(recipe: Recipe, source: str = "/clips/s1.png") -> list[str]:
    return build_argv(Conversion(Path(source), Path("/out/s1.mov.part"), recipe))


def still_png(folder: Path, size: str = "65x37") -> Path:
    """One frame of a test pattern at an odd size, as a picture file holds it."""
    path = folder / "still.png"
    ffmpeg("-f", "lavfi", "-i", f"testsrc=s={size}:d=1", "-frames:v", "1", str(path))
    return path


def tagged_clip(folder: Path) -> Path:
    """Two seconds at 24 fps whose every frame differs, tagged Rec.709."""
    return make_clip(folder, ClipSpec(name="moving.mov", frames=48, colour=BT709))


def make(source: Path, recipe: Recipe) -> tuple[MediaFacts, MediaFacts]:
    """Makes the clip the way an apply run does and gives the facts before and after."""
    before = probe(source)
    part = source.parent / "made.mov.part"
    claim(part)
    FfmpegConverter().convert(Conversion(source, part, recipe, before.duration_s))
    return before, probe(part)


def frame_sums(path: Path) -> list[str]:
    """The MD5 of each decoded picture, so that two frames compare by content."""
    argv = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:v", "-f", "framemd5"]
    done = subprocess.run([*argv, "-"], capture_output=True, text=True, timeout=60, check=True)
    return [line.rsplit(",", 1)[-1].strip() for line in done.stdout.splitlines() if line[:1] == "0"]


def one_frame(source: Path, number: int) -> Path:
    """Frame `number` alone, encoded as the made clip is, so its decoded picture is comparable."""
    path = source.parent / f"frame{number}.mov"
    trim = f"trim=start_frame={number}:end_frame={number + 1}"
    ffmpeg("-i", str(source), "-vf", trim, "-c:v", "prores_ks", "-profile:v", "2", str(path))
    return path


class TestMade:
    @pytest.mark.parametrize(
        ("fields", "message"),
        [
            pytest.param({"kind": "zoom", "frames": 1}, "made kind must be one of", id="kind"),
            pytest.param({"kind": "loop", "frames": 0}, "made frames must be", id="no-frames"),
            pytest.param(
                {"kind": "freeze", "frames": 1}, "only a freeze, names the frame", id="no-frame"
            ),
            pytest.param(
                {"kind": "loop", "frames": 1, "until_frame": 3},
                "only a freeze, names the frame",
                id="loop-with-frame",
            ),
            pytest.param(
                {"kind": "freeze", "frames": 1, "until_frame": 0},
                "until_frame must be a whole number, 1 or more",
                id="frame-zero",
            ),
            pytest.param(
                {"kind": "title", "frames": 1, "text": "Hi"},
                "only a title card, has a text and a size",
                id="title-without-size",
            ),
            pytest.param(
                {"kind": "loop", "frames": 1, "text": "Hi", "size": (4, 2)},
                "only a title card, has a text and a size",
                id="loop-with-text",
            ),
            pytest.param(
                {"kind": "title", "frames": 1, "text": " ", "size": (4, 2)},
                "title text must be a non-empty text",
                id="blank-text",
            ),
            pytest.param(
                {"kind": "title", "frames": 1, "text": "Hi", "size": (5, 2)},
                "both sides of a size are even",
                id="odd-size",
            ),
            pytest.param(
                {"kind": "title", "frames": 1, "text": "Hi", "size": (4,)},
                "a size is a pair",
                id="one-side",
            ),
        ],
    )
    def test_a_made_clip_that_makes_no_sense_is_refused(
        self, fields: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            Made(**fields)

    def test_a_made_clip_prints_every_field(self) -> None:
        made = Made("title", 48, text="The end", size=(1080, 1920))

        assert made.as_dict() == {
            "kind": "title",
            "frames": 48,
            "until_frame": None,
            "text": "The end",
            "size": [1080, 1920],
        }


class TestRecipe:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            pytest.param({"video": "h264"}, "a made loop is encoded as prores", id="loop-h264"),
            pytest.param({"video": "copy", "fps": None}, "encoded as prores", id="loop-copy"),
            pytest.param({"fps": None}, "an encoded picture needs fps", id="no-fps"),
            pytest.param({"audio": "pcm"}, "has no sound of its own", id="pcm"),
            pytest.param({"made": {"kind": "loop"}}, "made must be a Made", id="not-made"),
        ],
    )
    def test_a_made_recipe_that_cannot_be_kept_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            replace(LOOP, **changes)

    def test_a_title_card_is_h264_and_nothing_else_is(self) -> None:
        card = Made("title", 2, text="End", size=(4, 2))

        assert made_recipe(card).video == "h264"
        with pytest.raises(ValueError, match="only a made title card is encoded as h264"):
            replace(LOOP, video="h264", made=None)

    def test_a_made_clip_without_sound_has_no_length_of_sound(self) -> None:
        assert replace(LOOP, audio="none", audio_channels=0, audio_samples=None).made is not None

    def test_a_made_clip_lasts_its_frames_at_its_rate(self) -> None:
        assert made_recipe(Made("loop", 25), fps=Rate(25, 1)).made_seconds == 1.0
        assert replace(LOOP, made=None).made_seconds is None

    def test_the_made_part_is_printed_only_when_there_is_one(self) -> None:
        assert LOOP.as_dict()["made"] == Made("loop", FRAMES).as_dict()
        assert "made" not in replace(LOOP, made=None).as_dict()


class TestCommands:
    def test_a_still_is_read_again_and_again_at_the_rate_of_the_clip(self) -> None:
        argv = argv_of(LOOP)
        source = argv.index("-i")

        assert argv[source - 6 : source + 2] == [
            "-loop",
            "1",
            "-framerate",
            "24/1",
            "-protocol_whitelist",
            "file",
            "-i",
            "/clips/s1.png",
        ]

    def test_a_still_is_cut_even_and_converted_with_the_rec709_matrix(self) -> None:
        argv = argv_of(LOOP)

        assert argv[argv.index("-vf") + 1] == (
            "crop=trunc(iw/2)*2:trunc(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv"
        )
        assert argv[argv.index("-frames:v") + 1] == str(FRAMES)

    def test_a_freeze_trims_the_frame_before_its_end_and_clones_it(self) -> None:
        argv = argv_of(FREEZE, "/clips/s1.mov")

        assert "-loop" not in argv
        assert argv[argv.index("-vf") + 1] == (
            "trim=start_frame=30:end_frame=31,setpts=PTS-STARTPTS,"
            "tpad=stop_mode=clone:stop=-1,fps=24/1,crop=trunc(iw/2)*2:trunc(ih/2)*2"
        )

    def test_a_made_clip_is_given_the_time_of_its_source_and_its_own_length(self) -> None:
        limits: list[float] = []

        def run(argv: tuple[str, ...], **options: Any) -> subprocess.CompletedProcess[bytes]:  # noqa: ANN401
            limits.append(options["timeout"])
            return subprocess.CompletedProcess(argv, 0, b"", b"")

        part = Path("/out/s1.mov.part")
        FfmpegConverter(run).convert(Conversion(Path("/clips/s1.png"), part, LOOP))
        FfmpegConverter(run).convert(Conversion(Path("/clips/s1.mov"), part, FREEZE, 10.0))

        assert limits == [timeout_for(0.5), timeout_for(10.5)]


@requires_ffmpeg
class TestLoopedStill:
    def test_a_still_becomes_an_even_prores_clip_of_the_frames_asked_for(
        self, tmp_path: Path
    ) -> None:
        before, after = make(still_png(tmp_path), LOOP)

        assert after.video is not None
        assert (after.video.codec, after.video.width, after.video.height) == ("prores", 64, 36)
        assert (after.video.frames, after.video.r_frame_rate) == (FRAMES, FPS)
        assert Verifier().verify(before, LOOP, after) == ()

    def test_every_frame_of_the_clip_is_the_still(self, tmp_path: Path) -> None:
        _, after = make(still_png(tmp_path, "64x36"), LOOP)

        assert len(set(frame_sums(after.path))) == 1

    def test_the_clip_is_left_untagged_as_an_ai_take_is(self, tmp_path: Path) -> None:
        _, after = make(still_png(tmp_path), LOOP)

        assert after.video is not None
        assert (after.video.colour_primaries, after.video.colour_space) == (None, None)

    def test_without_silence_the_clip_has_no_sound(self, tmp_path: Path) -> None:
        recipe = replace(LOOP, audio="none", audio_channels=0, audio_samples=None)

        before, after = make(still_png(tmp_path), recipe)

        assert after.audio_streams == 0
        assert Verifier().verify(before, recipe, after) == ()


@requires_ffmpeg
class TestHeldFrame:
    def test_every_frame_is_the_one_before_the_end_asked_for(self, tmp_path: Path) -> None:
        source = tagged_clip(tmp_path)

        _, after = make(source, FREEZE)

        assert frame_sums(after.path) == frame_sums(one_frame(source, 30)) * FRAMES
        assert frame_sums(one_frame(source, 29)) != frame_sums(one_frame(source, 30))

    def test_the_clip_keeps_the_colour_of_its_source_and_passes(self, tmp_path: Path) -> None:
        before, after = make(tagged_clip(tmp_path), FREEZE)

        assert after.video is not None
        assert after.video.colour_primaries == "bt709"
        assert Verifier().verify(before, FREEZE, after) == ()


@pytest.fixture(scope="module")
def looped(tmp_path_factory: pytest.TempPathFactory) -> tuple[MediaFacts, MediaFacts]:
    return make(still_png(tmp_path_factory.mktemp("looped")), LOOP)


@requires_ffmpeg
class TestCheck:
    @pytest.mark.parametrize(
        ("changes", "code"),
        [
            pytest.param({"frames": FRAMES - 1}, "prepared_frames", id="frames"),
            pytest.param({"width": 66}, "prepared_size", id="size"),
            pytest.param({"codec": "h264"}, "prepared_picture", id="codec"),
            pytest.param({"pix_fmt": "yuv420p"}, "prepared_picture", id="format"),
            pytest.param({"r_frame_rate": Rate(25, 1)}, "prepared_frame_rate", id="rate"),
        ],
    )
    def test_a_made_clip_that_breaks_a_promise_fails_by_its_code(
        self, looped: tuple[MediaFacts, MediaFacts], changes: dict[str, Any], code: str
    ) -> None:
        before, after = looped

        found = Verifier().verify(before, LOOP, in_picture(after, **changes))

        assert [(each.level, each.code) for each in found] == [("fail", code)]

    def test_the_promised_size_is_the_source_cut_even(
        self, looped: tuple[MediaFacts, MediaFacts]
    ) -> None:
        before, after = looped

        (found,) = Verifier().verify(before, LOOP, in_picture(after, height=37))

        assert found.message == "the picture is 64x37, 64x36 was promised"


class Refusing:
    """A gate that fails every file, to show that its failure stops a still."""

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]:
        return (QcFinding("fail", "size_broken", "the picture is broken"),)


class Passing:
    """A gate that lets every file through, so the rules' own checks are reached."""

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]:
        return ()


class TestStillJudged:
    def test_a_picture_file_is_looped_into_its_shot_with_stereo_silence(self) -> None:
        judgement = PrepareRules().judge(PNG, STILL_JOB)

        assert judgement.outcome == "prepare"
        assert judgement.recipe == LOOP
        assert [(each.code, each.reasons) for each in judgement.actions] == [
            ("silence_add", ("no_audio",)),
            ("still_clip", ("still_image",)),
        ]
        assert judgement.actions[1].detail == (
            "png 65x37 looped into 12 frames at 24/1 fps, ProRes 422, cut to 64x36"
        )

    def test_without_silence_the_loop_has_no_sound(self) -> None:
        job = replace(STILL_JOB, silence="leave")

        recipe = PrepareRules().judge(PNG, job).recipe

        assert recipe == replace(LOOP, audio="none", audio_channels=0, audio_samples=None)

    def test_a_hold_of_a_picture_file_is_a_loop_named_a_hold(self) -> None:
        job = replace(STILL_JOB, made=Made("freeze", FRAMES, until_frame=40))

        judgement = PrepareRules().judge(PNG, job)

        assert judgement.recipe == LOOP
        assert [(each.code, each.reasons) for each in judgement.actions][1:] == [
            ("hold_clip", ("hold_fallback",))
        ]

    def test_a_still_shot_whose_file_moves_is_judged_as_a_clip(self) -> None:
        judgement = PrepareRules().judge(fine_clip(), STILL_JOB)

        assert (judgement.outcome, judgement.recipe) == ("unchanged", None)

    @pytest.mark.parametrize(
        ("rules", "picture", "code"),
        [
            pytest.param(Refusing(), PNG, "size_broken", id="gate"),
            pytest.param(None, in_picture(PNG, width=None), "still_size", id="no-size"),
            pytest.param(None, in_picture(PNG, height=1), "still_size", id="one-row"),
        ],
    )
    def test_a_picture_that_cannot_be_looped_is_refused(
        self, rules: Refusing | None, picture: MediaFacts, code: str
    ) -> None:
        judgement = PrepareRules(rules).judge(picture, STILL_JOB)

        assert (judgement.outcome, judgement.reason_code) == ("refused", code)

    @pytest.mark.parametrize(
        "changes",
        [
            pytest.param({"made": Made("loop", 1)}, id="made-without-rate"),
            pytest.param({"fps": FPS}, id="rate-without-made"),
        ],
    )
    def test_a_job_has_a_rate_exactly_when_it_makes_a_clip(self, changes: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match="needs the timeline's rate, and only such a clip"):
            Job("shot", RATE, **changes)

    def test_a_loop_is_estimated_by_its_own_frames_and_its_silence(self) -> None:
        picture = 4.7 * 65 * 37 * FRAMES / 8
        sound = 3 * 2 * SAMPLES

        assert estimate_bytes(PNG, LOOP) == math.ceil((picture + sound) * 1.1)


HOLD_JOB = Job("shot", RATE, made=Made("freeze", FRAMES, until_frame=31), fps=FPS)


class TestHeldJudged:
    def test_the_frame_before_the_shown_end_is_held_under_stereo_silence(self) -> None:
        judgement = PrepareRules().judge(fine_clip(), HOLD_JOB)

        assert (judgement.outcome, judgement.recipe) == ("prepare", FREEZE)
        assert [(each.code, each.reasons) for each in judgement.actions] == [
            ("silence_add", ("no_audio",)),
            ("hold_clip", ("hold_fallback",)),
        ]
        assert judgement.actions[1].detail == (
            "frame 30 of 121 held for 12 frames at 24/1 fps, ProRes 422"
        )

    @pytest.mark.parametrize(("until", "held"), [(121, 121), (122, 121), (5000, 121), (1, 1)])
    def test_a_shown_end_past_the_file_holds_its_last_frame(self, until: int, held: int) -> None:
        job = replace(HOLD_JOB, made=Made("freeze", FRAMES, until_frame=until))

        recipe = PrepareRules().judge(fine_clip(), job).recipe

        assert recipe == made_recipe(Made("freeze", FRAMES, until_frame=held))

    def test_an_odd_clip_says_it_is_cut_even(self) -> None:
        clip = in_picture(fine_clip(), width=171, height=97)

        detail = PrepareRules().judge(clip, HOLD_JOB).actions[1].detail

        assert detail.endswith("ProRes 422, cut to 170x96")

    def test_the_held_clip_keeps_none_of_the_sound_of_the_clip(self) -> None:
        recipe = PrepareRules().judge(fine_clip(), replace(HOLD_JOB, silence="leave")).recipe

        assert recipe == replace(FREEZE, audio="none", audio_channels=0, audio_samples=None)

    @pytest.mark.parametrize(
        ("rules", "clip", "code"),
        [
            pytest.param(Refusing(), fine_clip(), "size_broken", id="gate"),
            pytest.param(None, in_picture(fine_clip(), frames=None), "no_frames", id="gate-frames"),
            pytest.param(None, fine_clip(kind="audio", video=None), "no_video", id="sound-file"),
            pytest.param(
                Passing(), in_picture(fine_clip(), frames=None), "hold_frames", id="frames"
            ),
            pytest.param(
                Passing(), in_picture(fine_clip(), frames=0), "hold_frames", id="no-frame"
            ),
            pytest.param(None, in_picture(fine_clip(), width=None), "hold_size", id="no-size"),
            pytest.param(None, in_picture(fine_clip(), height=1), "hold_size", id="one-row"),
        ],
    )
    def test_a_clip_whose_frame_cannot_be_held_is_refused(
        self, rules: Refusing | Passing | None, clip: MediaFacts, code: str
    ) -> None:
        judgement = PrepareRules(rules).judge(clip, HOLD_JOB)

        assert (judgement.outcome, judgement.reason_code) == ("refused", code)

    def test_a_hold_is_estimated_by_its_own_frames(self) -> None:
        clip = fine_clip()

        assert estimate_bytes(clip, FREEZE) < estimate_bytes(clip, made_recipe(Made("loop", 48)))


class TestStillPlanned:
    def test_a_still_of_a_manifest_is_planned_as_a_loop_named_after_its_shot(
        self, tmp_path: Path
    ) -> None:
        rig = Rig(tmp_path)
        rig.add(PNG.path, PNG)
        still = Candidate("s1", "shot", PNG.path, origin="still", made=Made("loop", FRAMES))

        (item,) = rig.plan(still, fps=FPS).items

        assert (item.outcome, item.recipe, item.target) == ("prepare", LOOP, tmp_path / "s1.mov")
        assert item.estimated_bytes == estimate_bytes(PNG, LOOP)

    def test_a_picture_file_given_alone_is_still_left_out(self, tmp_path: Path) -> None:
        rig = Rig(tmp_path)
        rig.add(PNG.path, PNG)

        plan = rig.plan(Candidate("s1", "file", PNG.path))

        assert [(each.key, each.reason) for each in plan.skipped] == [
            ("s1", "a still image is not prepared")
        ]
