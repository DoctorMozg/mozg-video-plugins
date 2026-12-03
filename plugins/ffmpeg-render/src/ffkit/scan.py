"""`ffkit scan`: shot cuts, motion and loudness profiles, silences, action peaks and ranked
candidate moments of one long video, written as `ffkit-scan/1` with a contact sheet per candidate.

Needs numpy (`python3 -m pip install numpy`); the render path never imports this module.
"""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import asdict, dataclass
from fractions import Fraction
from itertools import islice
from pathlib import Path
from typing import Any, TypedDict

import numpy as np

from ffkit.probe import Prober
from ffkit.scandata import ScanError, ScanFile, ScanPaths, choose_paths
from ffkit.scanmedia import AudioProfile, MediaScanner, VideoProfile
from ffkit.scansignal import (
    KIND_MOTION,
    KIND_SOUND,
    Candidate,
    Floats,
    Peak,
    Phrase,
    Settings,
    bin_to_steps,
    frame_levels,
    merge_peaks,
    normalise_motion,
    pick_peaks,
    rank_candidates,
    silence_mask,
    sound_onset_strength,
)
from ffkit.scanspeech import (
    MODES,
    SpeechSettings,
    choose_mode,
    pick_vocabulary,
    place_words,
    rank_hybrid,
)
from ffkit.scantranscript import Transcript, read_transcript

LOG = logging.getLogger(__name__)

DEFAULT_STEP_S = 0.1
MIN_STEP_S = 0.02
MAX_STEP_S = 1.0
DEFAULT_CUT_THRESHOLD = 8.0
DEFAULT_MIN_SHOT_S = 0.5
DEFAULT_SILENCE_DB = -40.0
MIN_SILENCE_S = 0.4
DEFAULT_TOP = 10
TIMEOUT_BASE_S = 120.0
HOP_S = 0.01
SOUND_START_S = 0.25
SMOOTH = np.array([0.25, 0.5, 0.25])


@dataclass(frozen=True)
class ScanOptions:
    step_s: float = DEFAULT_STEP_S
    cut_threshold: float = DEFAULT_CUT_THRESHOLD
    min_shot_s: float = DEFAULT_MIN_SHOT_S
    silence_db: float = DEFAULT_SILENCE_DB
    top: int = DEFAULT_TOP
    timeout_s: float | None = None
    transcript: Path | None = None
    mode: str = "motion"
    language: str | None = None
    keywords: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}, got {self.mode!r}")
        if not MIN_STEP_S <= self.step_s <= MAX_STEP_S:
            raise ValueError(
                f"step must be {MIN_STEP_S:g} to {MAX_STEP_S:g} s, got {self.step_s:g}"
            )
        if self.top < 1:
            raise ValueError(f"top must be at least 1, got {self.top}")


@dataclass(frozen=True)
class ScanResult:
    paths: ScanPaths
    scan: ScanFile
    elapsed_s: float

    @property
    def speed(self) -> float:
        """Seconds of video scanned per second of wall time."""
        return self.scan.duration_s / max(self.elapsed_s, 1e-9)


def filter_cuts(
    found: list[tuple[float, float]], min_shot_s: float, duration: float
) -> list[tuple[float, float]]:
    """Cuts at least `min_shot_s` from each other and from both ends; of two that are closer, the
    one with the higher score stays (a dissolve is reported twice)."""
    kept: list[tuple[float, float]] = []
    for t, score in sorted(found):
        if t < min_shot_s or duration - t < min_shot_s:
            continue
        if kept and t - kept[-1][0] < min_shot_s:
            if score > kept[-1][1]:
                kept[-1] = (t, score)
            continue
        kept.append((t, score))
    return kept


class Scanner:
    def __init__(
        self,
        prober: Prober,
        settings: Settings | None = None,
        speech: SpeechSettings | None = None,
    ) -> None:
        self._prober = prober
        self._settings = settings or Settings()
        self._speech = speech or SpeechSettings()

    def scan(self, video: Path, out_dir: Path, options: ScanOptions) -> ScanResult:
        began = time.monotonic()
        facts = self._prober.probe(video)
        if not facts.has_video or facts.is_image or not facts.duration_s:
            raise ScanError(f"{video} has no video of a known length to scan")
        duration = float(facts.duration_s)
        transcript = read_transcript(options.transcript) if options.transcript else Transcript([])
        media = MediaScanner(options.timeout_s or TIMEOUT_BASE_S + duration)
        step = options.step_s
        profile = media.video_pass(video, step, options.cut_threshold)
        if profile.motion.size < 2:
            raise ScanError(f"{video} gave {profile.motion.size} frame(s); nothing to scan")
        audio = (
            media.audio_pass(video, options.silence_db, MIN_SILENCE_S, duration)
            if facts.has_audio
            else AudioProfile(np.zeros(0, np.float32), [])
        )
        scan = self._analyse(video, facts.fps, duration, profile, audio, transcript, options)
        paths = self._write(media, video, out_dir, scan)
        return ScanResult(paths, scan, time.monotonic() - began)

    def _analyse(
        self,
        video: Path,
        fps: Fraction | None,
        duration: float,
        profile: VideoProfile,
        audio: AudioProfile,
        transcript: Transcript,
        options: ScanOptions,
    ) -> ScanFile:
        settings, step = self._settings, options.step_s
        count = profile.motion.size
        cuts = filter_cuts(profile.cuts, options.min_shot_s, duration)
        cut_times = [t for t, _ in cuts]
        motion = normalise_motion(profile.motion, cut_times, step, settings.motion_unit)
        smooth = np.convolve(motion, SMOOTH, mode="same")
        peaks = [
            Peak(round(i * step, 3), round(o * step, 3), min(1.0, s), KIND_MOTION)
            for i, o, s in pick_peaks(
                smooth,
                step,
                settings.min_motion_strength,
                settings.peak_radius_s,
                settings.floor_window_s,
            )
        ]
        loudness, sound_peaks = self._sound(audio, count, step)
        peaks = merge_peaks(peaks + sound_peaks, settings.merge_s)
        silent = (
            silence_mask(audio.silences, step, count) if audio.samples.size else np.zeros(count)
        )
        language = None
        mode = choose_mode(options.mode, transcript.phrases, duration, self._speech)
        if mode == "speech":
            words = transcript.words or place_words(transcript.phrases, audio.silences)
            language, vocab = pick_vocabulary(options.language, transcript.language, words)
            candidates = rank_hybrid(
                words,
                peaks,
                smooth,
                profile.spread,
                silent,
                step,
                cut_times,
                duration,
                transcript.phrases,
                options.keywords,
                vocab,
                settings,
                self._speech,
                options.top,
            )
        else:
            candidates = rank_candidates(
                peaks,
                smooth,
                profile.spread,
                silent,
                step,
                cut_times,
                duration,
                transcript.phrases,
                settings,
                options.top,
            )
        LOG.info(
            "%s: %s mode, %d cut(s), %d peak(s), %d candidate(s)",
            video.name,
            mode,
            len(cuts),
            len(peaks),
            len(candidates),
        )
        return ScanFile(
            source=str(video.resolve()),
            duration_s=round(duration, 3),
            fps=round(float(fps), 3) if fps else 0.0,
            cuts=[round(t, 3) for t in cut_times],
            step_s=step,
            motion=[round(float(x), 4) for x in motion],
            loudness_db=[round(float(x), 1) for x in loudness],
            silences=[{"start": round(a, 3), "end": round(b, 3)} for a, b in audio.silences],
            peaks=[_peak_dict(p) for p in peaks],
            candidates=[_candidate_dict(c, transcript.phrases) for c in candidates],
            extra={
                "samples": {
                    "spread": [round(float(x), 3) for x in profile.spread],
                    "motion_raw": [round(float(x), 3) for x in profile.motion],
                },
                "cut_scores": [round(s, 2) for _, s in cuts],
                "transcript": str(options.transcript.resolve()) if options.transcript else None,
                "mode": mode,
                "keywords": list(options.keywords),
                "language": language,
                "settings": _settings_dict(settings, options, self._speech),
            },
        )

    def _sound(self, audio: AudioProfile, count: int, step: float) -> tuple[Floats, list[Peak]]:
        if audio.samples.size == 0:
            return np.zeros(0), []
        settings = self._settings
        frames = frame_levels(audio.samples, 16000, HOP_S)
        loudness = bin_to_steps(frames, HOP_S, step, count, "energy")
        onset = sound_onset_strength(frames, HOP_S, settings.floor_window_s, settings.sound_unit_db)
        per_step = np.clip(bin_to_steps(onset, HOP_S, step, count, "max"), 0.0, 1.0)
        found = pick_peaks(
            per_step,
            step,
            settings.min_sound_strength,
            settings.peak_radius_s,
            settings.floor_window_s,
        )
        # The first frames carry the encoder's priming, not a sound.
        peaks = [
            Peak(round(i * step, 3), round(o * step, 3), min(1.0, s), KIND_SOUND)
            for i, o, s in found
            if i * step >= SOUND_START_S
        ]
        return loudness, peaks

    def _write(self, media: MediaScanner, video: Path, out_dir: Path, scan: ScanFile) -> ScanPaths:
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = choose_paths(out_dir, video.stem)
        paths.sheets.mkdir()
        try:
            for rank, candidate in enumerate(scan.candidates, start=1):
                media.contact_sheet(
                    video,
                    candidate["start"],
                    candidate["end"],
                    paths.sheets / f"cand-{rank:02d}.jpg",
                )
                candidate["sheet"] = f"{paths.sheets.name}/cand-{rank:02d}.jpg"
            scan.write_new(paths.scan)
        except BaseException:
            shutil.rmtree(paths.sheets, ignore_errors=True)
            raise
        return paths


def _peak_dict(peak: Peak) -> dict[str, Any]:
    return {
        "t": peak.t,
        "onset_t": peak.onset_t,
        "strength": round(peak.strength, 3),
        "kind": peak.kind,
        "kinds": list(peak.kinds or (peak.kind,)),
    }


class TranscriptCue(TypedDict):
    start: float
    end: float
    text: str
    clipped: bool


def _candidate_dict(candidate: Candidate, phrases: list[Phrase]) -> dict[str, Any]:
    overlapping = (
        phrase
        for phrase in phrases
        if phrase.start < candidate.end and phrase.end > candidate.start and phrase.text.strip()
    )
    transcript_cues: list[TranscriptCue] = [
        {
            "start": round(phrase.start, 3),
            "end": round(phrase.end, 3),
            "text": " ".join(phrase.text.split())[:160],
            "clipped": phrase.start < candidate.start - 1e-6 or phrase.end > candidate.end + 1e-6,
        }
        for phrase in islice(overlapping, 3)
    ]
    return {
        "start": candidate.start,
        "end": candidate.end,
        "score": candidate.score,
        "reasons": list(candidate.reasons),
        "transcript_cues": transcript_cues,
        **candidate.details,
    }


def _settings_dict(
    settings: Settings, options: ScanOptions, speech: SpeechSettings
) -> dict[str, Any]:
    return {
        "heuristic": True,
        "cut_threshold": options.cut_threshold,
        "min_shot_s": options.min_shot_s,
        "silence_db": options.silence_db,
        "silence_min_s": MIN_SILENCE_S,
        "motion": (
            "mean absolute change of a 160 px grey copy, per step, "
            "over the shot's quiet level (20th percentile)"
        ),
        "loudness_db": "mean power per step of 10 ms frames, dB re full scale (not LUFS)",
        "motion_unit": settings.motion_unit,
        "min_motion_strength": settings.min_motion_strength,
        "min_sound_strength": settings.min_sound_strength,
        "speech": asdict(speech),
    }


def summary_text(result: ScanResult) -> str:
    scan = result.scan
    lines = [
        f"scan: {result.paths.scan}",
        f"sheets: {result.paths.sheets}",
        f"mode: {scan.extra['mode']}",
        f"{scan.duration_s:.1f} s of video scanned in {result.elapsed_s:.1f} s "
        f"({result.speed:.1f}x real time); {len(scan.cuts)} cut(s), {len(scan.peaks)} peak(s), "
        f"{len(scan.silences)} silence(s)",
        "",
    ]
    for rank, c in enumerate(scan.candidates, start=1):
        lines.append(
            f"{rank:2d}. {c['start']:7.2f} - {c['end']:7.2f} s  score {c['score']:.2f}  "
            + "; ".join(c["reasons"])
        )
        anchors = []
        if "peak_t" in c:
            anchors.append(f"{c['peak_kind']} onset {c['onset_t']:.2f} s, peak {c['peak_t']:.2f} s")
        if anchor := c.get("speech_anchor"):
            anchors.append(f"{anchor['text']!r} at {anchor['time']:.2f} s")
        if cues := c.get("transcript_cues"):
            cue = cues[0]
            label = "clipped cue" if cue["clipped"] else "cue"
            anchors.append(f"{label} {cue['start']:.2f} to {cue['end']:.2f} s {cue['text']!r}")
        terms = c.get("score_terms", {}) | c.get("score_adjustments", {})
        strongest = sorted(terms, key=lambda name: -abs(terms[name]))[:3]
        contributions = ", ".join(
            f"{name.replace('_', ' ')} {terms[name]:+.2f}" for name in strongest if terms[name]
        )
        if c.get("rank_score", c["score"]) < c["score"]:
            contributions += f"; repeat-adjusted rank score {c['rank_score']:.2f}"
        evidence = [*anchors, c["sheet"], contributions]
        lines.append("    inspect " + "; ".join(part for part in evidence if part))
    return "\n".join(lines) + "\n"
