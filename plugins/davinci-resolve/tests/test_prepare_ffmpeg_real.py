"""The real ffmpeg making prepared files from tiny clips, read back with the real ffprobe."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import pytest
from dvrkit.cli_io import claim
from dvrkit.prepare_facts import picture_seconds, sound_seconds
from dvrkit.prepare_ffmpeg import Conversion, FfmpegConverter, FfmpegError
from dvrkit.prepare_model import Duck, Recipe, Silence
from dvrkit.prepare_rules import Job, Judgement, PrepareRules
from dvrkit.prepare_verify import Verifier
from dvrkit.probe import MediaFacts, Rate
from dvrkit.probe_rules import QcFinding
from media_files import ClipSpec, make_clip, requires_ffmpeg
from prepare_docs import copy_recipe
from prepare_media import (
    AIGC,
    SAMPLES,
    aigc_clip,
    codec_tag,
    decoded_sound,
    drifted_clip,
    hevc_clip,
    probe,
    provider_clip,
    silent_clip,
    stem_file,
    two_sounds_clip,
    webm_clip,
    with_sound,
)

BYTES_PER_SAMPLE = 3
LEFT_OUT = "audio_streams_dropped"
# Outside, then inside, a window of frames 36 to 48 for a stem that starts on frame 24.
SPANS = [(1.4, 1.9), (0.55, 0.95)]


@dataclass(frozen=True)
class Made:
    """One run of the whole chain on a source: what was decided, what came out, what was found."""

    judgement: Judgement
    before: MediaFacts
    part: Path
    after: MediaFacts
    findings: tuple[QcFinding, ...]

    @property
    def codes(self) -> list[str]:
        return [finding.code for finding in self.findings]

    @property
    def decided(self) -> list[str]:
        return [finding.code for finding in self.judgement.findings]


def make(source: Path, silence: Silence = "add", kind: str = "shot") -> Made:
    """Probes, judges, converts and verifies `source`, the way an apply run does for one item."""
    before = probe(source)
    judgement = PrepareRules().judge(before, Job(kind, 48000, silence=silence))  # type: ignore[arg-type]
    recipe = judgement.recipe
    assert recipe is not None, judgement
    suffix = "wav" if recipe.container == "wav" else "mov"
    part = source.parent / f"{source.stem}.{suffix}.part"
    claim(part)
    seconds = picture_seconds(before) if recipe.container == "mov" else sound_seconds(before)
    FfmpegConverter().convert(Conversion(source, part, recipe, seconds))
    after = probe(part)
    return Made(judgement, before, part, after, Verifier().verify(before, recipe, after))


def samples_of(path: Path, channels: int = 2) -> int:
    return len(decoded_sound(path)) // (BYTES_PER_SAMPLE * channels)


def ducked(folder: Path, windows: tuple[tuple[int, int], ...], start_frame: int = 0) -> Path:
    """A two-second mono sine baked as a bed that dips in `windows`, frames at 24 fps."""
    source = stem_file(folder, "bed.wav", codec="pcm_s16le", rate=48000, channels=1)
    recipe = Recipe("wav", None, "pcm", 48000, 1, duck=Duck(windows, start_frame, 24))
    part = folder / "bed_ducked.wav.part"
    claim(part)
    FfmpegConverter().convert(Conversion(source, part, recipe, 2.0))
    return part


def level_db(path: Path, start_s: float, end_s: float) -> float:
    """The RMS level of a mono 48 kHz file between two moments, in dB."""
    raw = decoded_sound(path)
    first, last = (round(at * 48000) * BYTES_PER_SAMPLE for at in (start_s, end_s))
    values = [
        int.from_bytes(raw[at : at + BYTES_PER_SAMPLE], "little", signed=True)
        for at in range(first, last, BYTES_PER_SAMPLE)
    ]
    return 10 * math.log10(sum(value * value for value in values) / len(values))


@requires_ffmpeg
class TestSoundThatIsRewritten:
    @pytest.mark.parametrize(("rate", "channels"), [(44100, 2), (32000, 1), (48000, 2), (22050, 1)])
    def test_aac_becomes_pcm_at_the_project_rate_with_the_same_channels(
        self, tmp_path: Path, rate: int, channels: int
    ) -> None:
        made = make(provider_clip(tmp_path, rate=rate, channels=channels))

        assert made.after.audio is not None
        assert (made.after.audio.codec, made.after.audio.sample_rate) == ("pcm_s24le", 48000)
        assert made.after.audio.channels == channels
        assert made.findings == ()

    def test_the_sound_has_exactly_as_many_samples_as_the_picture_needs(
        self, tmp_path: Path
    ) -> None:
        made = make(provider_clip(tmp_path))

        assert samples_of(made.part) == SAMPLES

    def test_the_picture_is_copied_frame_for_frame(self, tmp_path: Path) -> None:
        made = make(provider_clip(tmp_path))

        assert made.before.video is not None
        assert made.after.video is not None
        assert made.before.video.frames == made.after.video.frames == 25
        assert made.after.video.codec == made.before.video.codec == "h264"

    def test_the_actions_are_the_audio_rewrite_and_the_picture_copy(self, tmp_path: Path) -> None:
        made = make(provider_clip(tmp_path))

        assert [action.code for action in made.judgement.actions] == ["audio_rewrite", "video_copy"]

    def test_the_file_is_written_as_a_quicktime_mov_beside_the_mp4_it_came_from(
        self, tmp_path: Path
    ) -> None:
        source = provider_clip(tmp_path)

        made = make(source)

        assert source.read_bytes()[4:12] == b"ftypisom"
        assert made.part.read_bytes()[4:12] == b"ftypqt  "


@requires_ffmpeg
class TestSoundThatIsMissing:
    def test_silence_of_the_pictures_length_is_added(self, tmp_path: Path) -> None:
        made = make(silent_clip(tmp_path))

        assert made.after.audio is not None
        assert (made.after.audio.codec, made.after.audio.channels) == ("pcm_s24le", 2)
        assert samples_of(made.part) == SAMPLES
        assert made.findings == ()

    def test_the_added_silence_is_silent(self, tmp_path: Path) -> None:
        made = make(silent_clip(tmp_path))

        assert set(decoded_sound(made.part)) == {0}

    def test_a_request_to_leave_it_alone_leaves_the_file_unchanged(self, tmp_path: Path) -> None:
        facts = probe(silent_clip(tmp_path))

        judgement = PrepareRules().judge(facts, Job("shot", 48000, silence="leave"))

        assert (judgement.outcome, judgement.recipe) == ("unchanged", None)


@requires_ffmpeg
class TestSoundOfAnotherLength:
    def test_sound_199_ms_too_long_is_cut_to_the_picture(self, tmp_path: Path) -> None:
        source = with_sound(tmp_path, "long.mp4", 1.240667)

        made = make(source)

        assert samples_of(made.part) == SAMPLES
        assert made.findings == ()
        assert decoded_sound(made.part) == decoded_sound(source)[: SAMPLES * 2 * BYTES_PER_SAMPLE]

    def test_sound_87_ms_too_short_is_padded_with_silence_at_the_end(self, tmp_path: Path) -> None:
        source = with_sound(tmp_path, "short.mp4", 0.954667)
        wanted = 0.954667

        made = make(source)

        decoded = decoded_sound(made.part)
        quiet = int(0.08 * 48000) * 2 * BYTES_PER_SAMPLE
        assert samples_of(made.part) == SAMPLES
        assert set(decoded[-quiet:]) == {0}
        assert any(decoded[: int(wanted * 48000) * 6 // 2])

    def test_sound_the_probe_finds_in_order_still_gets_the_exact_length_when_it_is_rewritten(
        self, tmp_path: Path
    ) -> None:
        source = with_sound(tmp_path, "close.mp4", 1.05)

        made = make(source)

        assert samples_of(made.part) == SAMPLES


@requires_ffmpeg
class TestPictureThatIsCopied:
    def test_hevc_written_as_hev1_is_tagged_hvc1_so_that_apple_players_open_it(
        self, tmp_path: Path
    ) -> None:
        source = hevc_clip(tmp_path)

        made = make(source)

        assert codec_tag(source) == "hev1"
        assert codec_tag(made.part) == "hvc1"
        assert made.after.video is not None
        assert made.after.video.codec == "hevc"
        assert made.findings == ()

    def test_the_container_tags_of_kling_survive_the_move_into_a_mov(self, tmp_path: Path) -> None:
        made = make(aigc_clip(tmp_path))

        assert made.after.tags["AIGC"] == AIGC
        assert made.after.tags["title"] == "Shot"
        assert "container_tags_lost" not in made.codes

    def test_colour_tags_arrive_as_they_were(self, tmp_path: Path) -> None:
        spec = ClipSpec(
            name="tagged.mp4",
            frames=25,
            audio_codec="aac",
            colour=("bt709", "bt709", "bt709"),
            video_args=("-color_range", "tv"),
        )
        source = make_clip(tmp_path, spec)

        made = make(source)

        assert made.before.video is not None
        assert made.after.video is not None
        carried = ("colour_range", "colour_primaries", "colour_transfer", "colour_space")
        assert [getattr(made.after.video, name) for name in carried] == [
            getattr(made.before.video, name) for name in carried
        ]
        assert made.after.video.colour_primaries == "bt709"

    def test_a_clip_of_24n_plus_1_frames_keeps_all_of_them(self, tmp_path: Path) -> None:
        source = make_clip(tmp_path, ClipSpec(name="five.mp4", frames=49, audio_codec="aac"))

        made = make(source)

        assert made.after.video is not None
        assert made.after.video.frames == 49
        assert made.findings == ()


@requires_ffmpeg
class TestPictureThatDrifts:
    def test_it_becomes_prores_at_a_constant_rate_and_one_frame_more_is_reported(
        self, tmp_path: Path
    ) -> None:
        made = make(drifted_clip(tmp_path))

        before, after = made.before.video, made.after.video
        assert before is not None
        assert after is not None
        assert before.avg_frame_rate != before.r_frame_rate
        assert (after.codec, after.pix_fmt) == ("prores", "yuv422p10le")
        assert after.r_frame_rate == after.avg_frame_rate == Rate(24, 1)
        assert (before.frames, after.frames) == (48, 49)
        assert made.findings == ()

    def test_the_action_names_the_drift(self, tmp_path: Path) -> None:
        made = make(drifted_clip(tmp_path))

        assert [(action.code, action.reasons) for action in made.judgement.actions][-1] == (
            "video_transcode",
            ("frame_rate_drift",),
        )

    def test_the_sound_is_fitted_to_the_new_length(self, tmp_path: Path) -> None:
        made = make(drifted_clip(tmp_path))

        assert made.after.audio is not None
        assert made.after.audio.codec == "pcm_s24le"
        assert samples_of(made.part) == round(2.041667 * 48000)

    def test_colour_primaries_transfer_and_matrix_are_carried_into_prores(
        self, tmp_path: Path
    ) -> None:
        made = make(drifted_clip(tmp_path, colour=("bt709", "bt709", "bt709")))

        assert made.after.video is not None
        found = (
            made.after.video.colour_primaries,
            made.after.video.colour_transfer,
            made.after.video.colour_space,
        )
        assert found == ("bt709", "bt709", "bt709")
        assert made.findings == ()


@requires_ffmpeg
class TestSoundFiles:
    def test_aac_becomes_a_wav_of_24_bit_pcm_at_the_project_rate(self, tmp_path: Path) -> None:
        made = make(stem_file(tmp_path, "voice.m4a"), kind="stem")

        assert made.after.kind == "audio"
        assert made.after.audio is not None
        assert (
            made.after.audio.codec,
            made.after.audio.sample_rate,
            made.after.audio.channels,
        ) == (
            "pcm_s24le",
            48000,
            2,
        )
        assert made.findings == ()
        assert made.part.name == "voice.wav.part"

    def test_the_length_stays_within_what_the_codec_delay_explains(self, tmp_path: Path) -> None:
        made = make(stem_file(tmp_path, "voice.m4a"), kind="stem")

        assert made.after.duration_s == pytest.approx(2.0, abs=0.05)

    def test_mono_stays_mono(self, tmp_path: Path) -> None:
        made = make(stem_file(tmp_path, "voice.m4a", channels=1), kind="stem")

        assert made.after.audio is not None
        assert made.after.audio.channels == 1

    @pytest.mark.parametrize(
        ("name", "codec"), [("music.flac", "flac"), ("music.mp3", "libmp3lame")]
    )
    def test_flac_and_mp3_at_the_project_rate_stay_as_they_are(
        self, tmp_path: Path, name: str, codec: str
    ) -> None:
        facts = probe(stem_file(tmp_path, name, codec=codec, rate=48000))

        assert PrepareRules().judge(facts, Job("stem", 48000)).outcome == "unchanged"

    @pytest.mark.parametrize(
        ("name", "codec"), [("music.flac", "flac"), ("music.mp3", "libmp3lame")]
    )
    def test_flac_and_mp3_at_another_rate_are_converted(
        self, tmp_path: Path, name: str, codec: str
    ) -> None:
        made = make(stem_file(tmp_path, name, codec=codec, rate=44100), kind="stem")

        assert made.after.audio is not None
        assert (made.after.audio.codec, made.after.audio.sample_rate) == ("pcm_s24le", 48000)

    def test_a_wav_of_16_bit_pcm_at_the_project_rate_is_left_alone(self, tmp_path: Path) -> None:
        facts = probe(stem_file(tmp_path, "take.wav", codec="pcm_s16le", rate=48000))

        assert PrepareRules().judge(facts, Job("stem", 48000)).outcome == "unchanged"


@requires_ffmpeg
class TestBedsThatDip:
    """The window dip of the duck-bed recipe, measured as the recipe was: inside against out."""

    @pytest.mark.parametrize(
        ("start_s", "end_s", "down_db"),
        [
            pytest.param(0.0, 0.33, 0.0, id="before-the-attack"),
            pytest.param(0.5, 0.55, 8.0, id="fully-down-when-the-window-starts"),
            pytest.param(0.55, 0.95, 8.0, id="inside"),
            pytest.param(0.95, 1.0, 8.0, id="still-down-when-the-window-ends"),
            pytest.param(1.4, 1.9, 0.0, id="after-the-release"),
        ],
    )
    def test_the_bed_falls_8_db_in_its_window_and_nowhere_else(
        self, tmp_path: Path, start_s: float, end_s: float, down_db: float
    ) -> None:
        part = ducked(tmp_path, ((12, 24),))
        reference = level_db(tmp_path / "bed.wav", start_s, end_s)

        assert reference - level_db(part, start_s, end_s) == pytest.approx(down_db, abs=0.2)

    def test_overlapping_windows_make_one_dip_not_a_deeper_one(self, tmp_path: Path) -> None:
        part = ducked(tmp_path, ((12, 24), (20, 30)))

        found = level_db(tmp_path / "bed.wav", 0.55, 1.2) - level_db(part, 0.55, 1.2)

        assert found == pytest.approx(8.0, abs=0.2)

    def test_windows_count_from_the_frame_the_stem_starts_on(self, tmp_path: Path) -> None:
        part = ducked(tmp_path, ((36, 48),), start_frame=24)

        found = [level_db(tmp_path / "bed.wav", *span) - level_db(part, *span) for span in SPANS]

        assert found == [pytest.approx(0.0, abs=0.2), pytest.approx(8.0, abs=0.2)]

    def test_the_bed_keeps_its_length_rate_and_channel(self, tmp_path: Path) -> None:
        after = probe(ducked(tmp_path, ((12, 24),)))

        assert after.audio is not None
        assert (after.audio.codec, after.audio.sample_rate, after.audio.channels) == (
            "pcm_s24le",
            48000,
            1,
        )
        assert samples_of(tmp_path / "bed_ducked.wav.part", channels=1) == 96000


@requires_ffmpeg
class TestFilesThatCannotBeMade:
    def test_vp9_in_webm_is_refused_naming_the_codec(self, tmp_path: Path) -> None:
        facts = probe(webm_clip(tmp_path))

        judgement = PrepareRules().judge(facts, Job("shot", 48000))

        assert judgement.outcome == "refused"
        assert judgement.reason_code == "video_codec"
        assert judgement.reason is not None
        assert "'vp9'" in judgement.reason

    def test_ffmpeg_itself_cannot_copy_vp9_into_a_mov_and_names_the_file(
        self, tmp_path: Path
    ) -> None:
        source = webm_clip(tmp_path)
        part = tmp_path / "vp9.mov.part"
        claim(part)

        with pytest.raises(FfmpegError, match=r"ffmpeg failed on 'vp9.webm' \("):
            FfmpegConverter().convert(Conversion(source, part, copy_recipe(), 0.5))

    def test_surround_sound_is_refused_with_the_channel_count(self, tmp_path: Path) -> None:
        facts = probe(provider_clip(tmp_path, rate=48000, channels=6))

        judgement = PrepareRules().judge(facts, Job("shot", 48000))

        assert (judgement.outcome, judgement.reason_code) == ("refused", "audio_channels")
        assert judgement.reason is not None
        assert "6 channels" in judgement.reason


@requires_ffmpeg
class TestTwoSoundStreams:
    def test_only_the_first_is_used_and_the_decision_says_so(self, tmp_path: Path) -> None:
        source = two_sounds_clip(tmp_path)

        made = make(source)

        mono_bytes = SAMPLES * BYTES_PER_SAMPLE
        assert made.after.audio_streams == 1
        assert LEFT_OUT in made.decided
        assert decoded_sound(made.part) == decoded_sound(source)[:mono_bytes]


@requires_ffmpeg
class TestPathsThatAreNotPlain:
    def test_spaces_and_unicode_in_the_folder_and_the_file_name_work(self, tmp_path: Path) -> None:
        folder = tmp_path / "кадры 1 é"
        folder.mkdir()

        made = make(provider_clip(folder, name="shot_1.mp4"))

        assert made.findings == ()
        assert samples_of(made.part) == SAMPLES

    def test_a_file_name_that_looks_like_an_option_is_read_as_a_file(self, tmp_path: Path) -> None:
        source = provider_clip(tmp_path, name="-i.mp4")
        part = tmp_path / "o.mov.part"
        claim(part)

        FfmpegConverter().convert(Conversion(source, part, copy_recipe(), 1.04))

        assert probe(part).video_streams == 1
