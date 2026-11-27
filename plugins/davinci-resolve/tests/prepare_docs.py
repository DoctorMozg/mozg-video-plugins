"""Facts, jobs, recipes, items and plans for the dvr-prepare tests: each call builds a new value."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from dvrkit.prepare_model import (
    VIDEO_COPY,
    Action,
    DiskCheck,
    Plan,
    PlanItem,
    Recipe,
    Source,
)
from dvrkit.prepare_report import PrepareReport, ReportItem
from dvrkit.probe import AudioFacts, MediaFacts, Rate
from dvrkit.probe_rules import QcFinding
from probe_docs import healthy_audio, healthy_media, healthy_video

RATE = 48000
FPS = Rate(24, 1)
# 5.041667 s of picture at 48 kHz: the length of a 121-frame clip at 24 fps.
SAMPLES = 242000
CLIPS = Path("/clips")
OUT = Path("/out")


def provider_clip(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A clip as a generator delivers it: H.264, 24 fps, 121 frames, AAC at 44.1 kHz stereo."""
    sound = healthy_audio(codec="aac", sample_rate=44100, duration_s=5.056)
    base = healthy_media(path=CLIPS / "s1.mp4", audio=sound)
    return replace(base, **changes)


def fine_clip(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A clip that needs nothing: PCM at 48 kHz as long as the picture."""
    return replace(healthy_media(path=CLIPS / "s1.mov"), **changes)


def silent_clip(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A clip with a picture and no sound stream."""
    return replace(fine_clip(audio=None, audio_streams=0), **changes)


def drifted_clip(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A clip whose average rate fell to 23.9 fps against a nominal 24 fps, with fine sound."""
    video = healthy_video(avg_frame_rate=Rate(239, 10))
    return replace(fine_clip(video=video), **changes)


def stamped_clip(seconds: float, fps: Rate = FPS, **changes: Any) -> MediaFacts:  # noqa: ANN401
    """An AAC clip whose stamps end at `seconds` and whose average rate is 0.25% under `fps`."""
    frames = max(1, round(seconds * fps.value))
    video = healthy_video(
        duration_s=seconds,
        r_frame_rate=fps,
        avg_frame_rate=Rate(fps.num * 399, fps.den * 400),
        frames=frames,
        frames_claimed=frames,
    )
    sound = healthy_audio(codec="aac", duration_s=seconds)
    return replace(healthy_media(path=CLIPS / "s03.mp4", video=video, audio=sound), **changes)


def sound_file(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A 3 s stereo WAV of 24-bit PCM at 48 kHz, which needs nothing."""
    sound = AudioFacts(codec="pcm_s24le", sample_rate=RATE, channels=2, duration_s=3.0)
    base = MediaFacts(
        path=CLIPS / "v1.wav",
        kind="audio",
        container="wav",
        duration_s=3.0,
        size_bytes=864044,
        audio=sound,
        audio_streams=1,
    )
    return replace(base, **changes)


def aac_stem(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """A 3 s stereo AAC file at 44.1 kHz."""
    sound = AudioFacts(codec="aac", sample_rate=44100, channels=2, duration_s=3.0)
    return replace(sound_file(audio=sound, container="mov,mp4,m4a,3gp,3g2,mj2"), **changes)


def made_copy(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """What a correct run of copy_recipe leaves of provider_clip: its picture, PCM fitted to it."""
    sound = healthy_audio(codec="pcm_s24le", sample_rate=RATE, duration_s=SAMPLES / RATE)
    return replace(healthy_media(path=OUT / "s1.mov", audio=sound), **changes)


def made_prores(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """What a correct run of prores_recipe leaves of drifted_clip: constant rate, range tag gone."""
    video = healthy_video(codec="prores", pix_fmt="yuv422p10le", bit_depth=10, colour_range=None)
    return replace(fine_clip(path=OUT / "s1.mov", video=video), **changes)


def made_wav(**changes: Any) -> MediaFacts:  # noqa: ANN401
    """What a correct run of wav_recipe leaves of aac_stem."""
    return replace(sound_file(path=OUT / "v1.wav"), **changes)


def copy_recipe(**changes: Any) -> Recipe:  # noqa: ANN401
    """A picture copy beside sound written as 24-bit PCM, fitted to 121 frames."""
    base = Recipe("mov", "copy", "pcm", RATE, 2, audio_samples=SAMPLES)
    return replace(base, **changes)


def prores_recipe(**changes: Any) -> Recipe:  # noqa: ANN401
    """A constant-frame-rate transcode at 24 fps beside the source sound, kept as it is."""
    base = Recipe("mov", "prores", "keep", RATE, 2, fps=Rate(24, 1))
    return replace(base, **changes)


def wav_recipe(**changes: Any) -> Recipe:  # noqa: ANN401
    """A sound file written as stereo 24-bit PCM at 48 kHz."""
    return replace(Recipe("wav", None, "pcm", RATE, 2), **changes)


def action(**changes: Any) -> Action:  # noqa: ANN401
    return replace(Action(VIDEO_COPY, ("mov_container",), "h264 copied"), **changes)


def source(name: str = "s1.mp4", **changes: Any) -> Source:  # noqa: ANN401
    return replace(Source(CLIPS / name, size=1000, sha256="a" * 64), **changes)


def item(key: str = "s1", **changes: Any) -> PlanItem:  # noqa: ANN401
    """A shot to be prepared by a picture copy, its copy going to /out/<key>.mov."""
    base = PlanItem(
        key=key,
        kind="shot",
        source=source(f"{key}.mp4"),
        outcome="prepare",
        actions=(action(),),
        recipe=copy_recipe(),
        target=OUT / f"{key}.mov",
        estimated_bytes=1000,
        facts=provider_clip(path=CLIPS / f"{key}.mp4"),
    )
    return replace(base, **changes)


def unchanged_item(key: str = "s2", **changes: Any) -> PlanItem:  # noqa: ANN401
    base = PlanItem(
        key=key,
        kind="shot",
        source=source(f"{key}.mov"),
        outcome="unchanged",
        facts=fine_clip(path=CLIPS / f"{key}.mov"),
    )
    return replace(base, **changes)


def refused_item(key: str = "s3", **changes: Any) -> PlanItem:  # noqa: ANN401
    base = PlanItem(
        key=key,
        kind="shot",
        source=source(f"{key}.webm"),
        outcome="refused",
        reason="the picture is 'vp9', which a MOV file cannot hold",
        reason_code="video_codec",
    )
    return replace(base, **changes)


def plan_of(*items: PlanItem, **changes: Any) -> Plan:  # noqa: ANN401
    """A plan of these items into /out with room to spare."""
    base = Plan(
        created_at="2026-10-19T12:00:00Z",
        out=OUT,
        silence="add",
        audio_rate=RATE,
        items=tuple(items),
        skipped=(),
        disk=DiskCheck(free_bytes=10**12, needed_bytes=1000, min_free_bytes=2 * 2**30),
    )
    return replace(base, **changes)


def report_prepared(key: str = "s1", **changes: Any) -> ReportItem:  # noqa: ANN401
    """A shot whose copy was made, with what was read of both files."""
    base = ReportItem(
        key=key,
        kind="shot",
        status="prepared",
        source=CLIPS / f"{key}.mp4",
        source_sha256="a" * 64,
        prepared=OUT / f"{key}.mov",
        prepared_sha256="b" * 64,
        actions=(action(),),
        facts_before=provider_clip(path=CLIPS / f"{key}.mp4").as_dict(),
        facts_after=made_copy(path=OUT / f"{key}.mov").as_dict(),
        findings=(QcFinding("warn", "container_tags_lost", "the tag 'AIGC' was not kept"),),
    )
    return replace(base, **changes)


def report_unchanged(key: str = "s2", **changes: Any) -> ReportItem:  # noqa: ANN401
    """A shot that needed nothing: its prepared file is the original."""
    facts = fine_clip(path=CLIPS / f"{key}.mov").as_dict()
    base = ReportItem(
        key=key,
        kind="shot",
        status="unchanged",
        source=CLIPS / f"{key}.mov",
        source_sha256="c" * 64,
        prepared=CLIPS / f"{key}.mov",
        prepared_sha256="c" * 64,
        facts_before=facts,
        facts_after=facts,
    )
    return replace(base, **changes)


def report_refused(key: str = "s3", **changes: Any) -> ReportItem:  # noqa: ANN401
    reason = "the picture is 'vp9', which a MOV file cannot hold"
    base = ReportItem(
        key=key,
        kind="shot",
        status="refused",
        source=CLIPS / f"{key}.webm",
        source_sha256="d" * 64,
        findings=(QcFinding("fail", "video_codec", reason),),
    )
    return replace(base, **changes)


def report_failed(key: str = "s4", **changes: Any) -> ReportItem:  # noqa: ANN401
    base = ReportItem(
        key=key,
        kind="stem",
        status="failed",
        source=CLIPS / f"{key}.m4a",
        source_sha256="e" * 64,
        actions=(action(),),
        findings=(QcFinding("fail", "ffmpeg_failed", "ffmpeg failed on 's4.m4a' (exit code 1)"),),
    )
    return replace(base, **changes)


def report_of(*items: ReportItem, **changes: Any) -> PrepareReport:  # noqa: ANN401
    base = PrepareReport(
        created_at="2026-10-21T10:00:00Z",
        out=OUT,
        silence="add",
        audio_rate=RATE,
        items=tuple(items),
    )
    return replace(base, **changes)


def as_json(report: PrepareReport) -> dict[str, Any]:
    """The report as its file must hold it: `as_dict` through JSON, so tuples read as lists."""
    found: dict[str, Any] = json.loads(json.dumps(report.as_dict()))
    return found
