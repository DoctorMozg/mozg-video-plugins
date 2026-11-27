"""Beats of a song with numpy alone: `ffkit beats` writes the song-analysis shape that
`ffkit beatfit` and `dvr-analyze-music --beats` read.

Onset strength is spectral flux on a log-magnitude STFT, the tempo comes from the autocorrelation
of that envelope under a log-Gaussian prior, the beats from dynamic programming (Ellis 2007), the
downbeats from the bar phase that carries the most low-band onset energy. The prior, the meter
and the hit rule are heuristics, not measured on more than a few songs."""

from __future__ import annotations

import hashlib
import importlib
import importlib.metadata
import importlib.util
import inspect
import json
import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from ffkit.beatdefaults import TRACKERS
from ffkit.errors import FfkitError
from ffkit.mediarun import ToolError, run_tool
from ffkit.weights import weights_dir

LOG = logging.getLogger(__name__)

RATE = 22050
N_FFT = 1024
HOP = 256
FRAME_S = HOP / RATE
LOW_BAND_HZ = 200.0
BPM_RANGE = (60.0, 200.0)
PRIOR_BPM = 120.0
# Width of the tempo prior in octaves (Ellis 2007 uses 1.4): a heuristic.
PRIOR_OCTAVES = 1.4
# How hard the beat tracker holds to the tempo against following onsets (Ellis 2007).
TIGHTNESS = 100.0
# The flux of a window peaks a little before the attack inside it: this much, found on synthetic
# clicks, is added to every beat time.
ONSET_LAG_S = 0.010
# Leading and trailing beats of the chain weaker than this share of the median beat are the
# tracker's warm-up and run-out.
WARM_UP_SHARE = 0.3
# Share of the autocorrelation at the best lag that its half lag needs to count as the beat: a
# heuristic set on one song.
DOUBLE_TIME_SHARE = 0.6
HITS_SHARE = 0.25
# A hit must stand this far over the median bar: a heuristic.
STAND_OUT = 1.5
DECODE_TIMEOUT_S = 300.0
CONTRACT_VERSION = "0.2.0"
TOOL = {"name": "ffkit beats", "version": "0.45.0"}
NUMPY_TOOL = {"name": "ffkit beats numpy tracker", "version": "0.45.0"}
# Beat This! imports these without declaring them, so each is asked for by name first.
BEAT_THIS_PACKAGES = ("torch", "einops", "soxr", "rotary_embedding_torch", "beat_this")
# The model folder of the shared weights cache, which `ffkit doctor weights --fetch` fills.
WEIGHTS_MODEL = "beat-this-final0"

Floats = NDArray[np.float64]


class BeatsError(FfkitError):
    """The song cannot be decoded or holds too little sound to find beats in."""


@dataclass(frozen=True)
class BeatAnalysis:
    beats_s: tuple[float, ...]
    downbeats_s: tuple[float, ...]
    hits_s: tuple[float, ...]
    bpm: float
    tool: dict[str, str]


def decode(path: Path) -> Floats:
    """The song as mono float samples at 22.05 kHz, decoded by ffmpeg."""
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1"]
    command += ["-ar", str(RATE), "-f", "f32le", "-"]
    try:
        done = run_tool(command, DECODE_TIMEOUT_S)
    except ToolError as error:
        raise BeatsError(f"cannot decode {path}: {error}") from error
    if not done.stdout:
        raise BeatsError(f"ffmpeg could not decode {path}: no sound")
    return np.frombuffer(done.stdout, dtype="<f4").astype(np.float64)


def _spectrum(samples: Floats) -> Floats:
    padded = np.pad(samples, (N_FFT // 2, N_FFT // 2), mode="reflect")
    count = 1 + (len(padded) - N_FFT) // HOP
    frames = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::HOP][:count]
    return np.abs(np.fft.rfft(frames * np.hanning(N_FFT), axis=1))


def onsets(samples: Floats) -> tuple[Floats, Floats]:
    """Onset strength of the whole sound and of the band under 200 Hz, one value per hop, each
    scaled to a standard deviation of 1."""
    magnitude = np.log1p(100.0 * _spectrum(samples))
    flux = np.maximum(np.diff(magnitude, axis=0, prepend=magnitude[:1]), 0.0)
    low_bins = int(LOW_BAND_HZ / (RATE / N_FFT)) + 1
    return _unit(flux.sum(axis=1)), _unit(flux[:, :low_bins].sum(axis=1))


def rises(samples: Floats) -> Floats:
    """How far the loudness (RMS) jumps at each hop over the 6 hops before it, linear in
    amplitude: the log of the flux squeezes a loud hit and a soft beat together."""
    padded = np.pad(samples, (N_FFT // 2, N_FFT // 2), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::HOP]
    rms = np.sqrt((frames**2).mean(axis=1))
    before = np.convolve(rms, np.ones(6) / 6, mode="full")[: len(rms)]
    rise: Floats = np.maximum(rms - np.concatenate([[0.0], before[:-1]]), 0.0)
    return rise


def _unit(values: Floats) -> Floats:
    spread = float(values.std())
    return values / spread if spread > 0 else values


def tempo(envelope: Floats) -> float:
    """Beats per minute at the strongest autocorrelation lag inside 60 to 200 bpm, weighted by a
    log-Gaussian prior around 120 bpm (a heuristic that settles octave errors)."""
    centred = envelope - envelope.mean()
    size = 1 << (2 * len(centred) - 1).bit_length()
    power = np.abs(np.fft.rfft(centred, size)) ** 2
    auto = np.fft.irfft(power, size)[: len(centred)]
    lags = np.arange(1, len(auto))
    bpm = 60.0 / (lags * FRAME_S)
    inside = (bpm >= BPM_RANGE[0]) & (bpm <= BPM_RANGE[1])
    if not inside.any():
        raise BeatsError("the sound is too short to measure a tempo")
    prior = np.exp(-0.5 * (np.log2(bpm / PRIOR_BPM) / PRIOR_OCTAVES) ** 2)
    score = np.where(inside, auto[1:] * prior, -np.inf)
    best = int(np.argmax(score))
    lag = float(lags[best])
    # A pulse at twice the tempo that is almost as strong is the beat, and this lag its half-time.
    half = round(lag / 2)
    faster = half >= 1 and 60.0 / (half * FRAME_S) <= BPM_RANGE[1]
    if faster and auto[half] >= DOUBLE_TIME_SHARE * auto[int(lag)]:
        best, lag = half - 1, float(half)
    if 0 < best < len(score) - 1 and np.isfinite(score[best - 1]) and np.isfinite(score[best + 1]):
        left, mid, right = score[best - 1], score[best], score[best + 1]
        bend = left - 2 * mid + right
        if bend < 0:
            lag += 0.5 * (left - right) / bend
    return 60.0 / (lag * FRAME_S)


def track(envelope: Floats, bpm: float) -> list[int]:
    """Beat frames by dynamic programming: each beat adds its onset strength and a penalty for an
    interval away from the period; the best chain is read back from the end."""
    period = 60.0 / bpm / FRAME_S
    smooth = np.convolve(envelope, np.hanning(5) / np.hanning(5).sum(), mode="same")
    size = len(smooth)
    score = smooth.copy()
    back = np.full(size, -1, dtype=np.int64)
    window = np.arange(-round(2 * period), -round(period / 2) + 1)
    penalty = -TIGHTNESS * np.log(-window / period) ** 2
    for frame in range(size):
        previous = frame + window
        keep = previous >= 0
        if not keep.any():
            continue
        candidates = score[previous[keep]] + penalty[keep]
        pick = int(np.argmax(candidates))
        # A chain may start at any frame, so a bad predecessor never costs more than none.
        if candidates[pick] > 0:
            score[frame] = smooth[frame] + candidates[pick]
            back[frame] = previous[keep][pick]
    tail = max(1, size - round(period))
    frame = tail + int(np.argmax(score[tail:])) if tail < size else int(np.argmax(score))
    chain = [frame]
    while back[chain[-1]] >= 0:
        chain.append(int(back[chain[-1]]))
    beats = chain[::-1]
    strength = [float(smooth[f]) for f in beats]
    floor = WARM_UP_SHARE * float(np.median(strength))
    while len(beats) > 2 and strength[0] < floor:
        beats, strength = beats[1:], strength[1:]
    # The chain runs on through silence at the end, where nothing is struck.
    while len(beats) > 2 and strength[-1] < floor:
        beats, strength = beats[:-1], strength[:-1]
    return beats


def bar_phase(low: Floats, frames: Sequence[int], meter: int) -> int:
    """Which of the `meter` beats of a bar is the downbeat: the phase whose beats carry the most
    low-band onset strength on average."""
    scores = []
    for phase in range(meter):
        picked = [float(low[max(0, f - 1) : f + 2].max()) for f in frames[phase::meter]]
        scores.append(float(np.mean(picked)) if picked else -1.0)
    return int(np.argmax(scores))


def strongest_downbeats(
    envelope: Floats, frames: Sequence[int], share: float = HITS_SHARE
) -> list[int]:
    """The indexes of the downbeats of the top `share` of the bars by onset strength there; only
    bars well over the median bar count, so a song without accents has none."""
    strengths = [float(envelope[max(0, f - 2) : f + 6].max()) for f in frames]
    if not strengths:
        return []
    keep = math.ceil(share * len(strengths))
    floor = STAND_OUT * float(np.median(strengths))
    ranked = sorted(range(len(strengths)), key=lambda i: (-strengths[i], i))
    return sorted(i for i in ranked[:keep] if strengths[i] > floor)


def weights_file(env: Mapping[str, str] | None = None) -> Path | None:
    """The Beat This! checkpoint in the shared weights cache, or None."""
    folder = weights_dir(env) / WEIGHTS_MODEL
    found = sorted(folder.glob("*.ckpt")) if folder.is_dir() else []
    return found[0] if found else None


def beat_this_gap() -> str | None:
    """Why Beat This! cannot run here, or None when it can."""
    for package in BEAT_THIS_PACKAGES:
        if importlib.util.find_spec(package) is None:
            return f"the package {package} is not installed"
    if weights_file() is None:
        return f"its checkpoint is not cached: ffkit doctor weights --fetch {WEIGHTS_MODEL}"
    return None


def track_beat_this(samples: Floats, checkpoint: Path) -> tuple[list[float], list[float]]:
    """Beats and downbeats in seconds from Beat This! on the CPU, loaded from `checkpoint`
    so that it never downloads."""
    torch = importlib.import_module("torch")
    inference = importlib.import_module("beat_this.inference")
    tracker_module = importlib.import_module("beat_this.model.beat_tracker")
    utils = importlib.import_module("beat_this.utils")
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    accepted = inspect.signature(tracker_module.BeatThis).parameters
    params = {k: v for k, v in state["hyper_parameters"].items() if k in accepted}
    model = tracker_module.BeatThis(**params)
    model.load_state_dict(utils.replace_state_dict_key(state["state_dict"], "model.", ""))
    tracker = inference.Audio2Beats(checkpoint_path=None, device="cpu", dbn=False)
    tracker.model = model.eval()
    beats, downbeats = tracker(np.asarray(samples, dtype=np.float32), RATE)
    return [float(t) for t in beats], [float(t) for t in downbeats]


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _numpy_beats(whole: Floats, low: Floats, meter: int) -> tuple[list[int], list[int], float]:
    bpm = tempo(whole)
    frames = track(whole, bpm)
    if len(frames) < meter + 1:
        raise BeatsError(f"only {len(frames)} beat(s) found at {bpm:.1f} bpm, too few for a bar")
    phase = bar_phase(low, frames, meter)
    LOG.info("%.1f bpm, %d beats, downbeat is beat %d of %d", bpm, len(frames), phase + 1, meter)
    return frames, frames[phase::meter], bpm


def _seconds(frames: Sequence[int]) -> tuple[float, ...]:
    return tuple(round(f * FRAME_S + ONSET_LAG_S, 4) for f in frames)


def _nearest_frames(times: Sequence[float]) -> list[int]:
    return [round(t / FRAME_S) for t in times]


def choose_tracker(wanted: str) -> str:
    """`beat-this` or `numpy`: `auto` takes Beat This! when it can run, else the numpy tracker."""
    if wanted not in TRACKERS:
        raise BeatsError(f"--tracker is one of {', '.join(TRACKERS)}, got {wanted!r}")
    gap = beat_this_gap()
    if wanted == "beat-this" and gap is not None:
        raise BeatsError(f"Beat This! cannot run: {gap}")
    if wanted == "auto":
        return "numpy" if gap else "beat-this"
    return wanted


def analyse(
    samples: Floats, meter: int = 4, share: float = HITS_SHARE, tracker: str = "numpy"
) -> BeatAnalysis:
    """Beats, downbeats and hits of the sound; `tracker` is `beat-this` or `numpy` as chosen."""
    if len(samples) < RATE * 4:
        raise BeatsError("the song is shorter than 4 s, too little to find beats in")
    if float(np.abs(samples).max()) < 1e-4:
        raise BeatsError("the song is silent, so there are no beats")
    whole, low = onsets(samples)
    if tracker == "beat-this":
        checkpoint = weights_file()
        assert checkpoint is not None
        beats, downbeats = track_beat_this(samples, checkpoint)
        if len(beats) < 2 or not downbeats:
            raise BeatsError("Beat This! found no grid in the song")
        bpm = 60.0 / float(np.median(np.diff(beats)))
        tool = {
            "name": "beat_this final0",
            "version": importlib.metadata.version("beat-this"),
            "weights_sha256": _file_sha256(checkpoint),
        }
        frames, bars = _nearest_frames(beats), _nearest_frames(downbeats)
        exact = (tuple(round(t, 4) for t in beats), tuple(round(t, 4) for t in downbeats))
    else:
        frames, bars, bpm = _numpy_beats(whole, low, meter)
        tool = dict(NUMPY_TOOL)
        exact = (_seconds(frames), _seconds(bars))
    hits = tuple(exact[1][i] for i in strongest_downbeats(rises(samples), bars, share))
    return BeatAnalysis(exact[0], exact[1], hits, bpm, tool)


def write_analysis(song: Path, found: BeatAnalysis, out: Path, share: float = HITS_SHARE) -> None:
    """Writes the song analysis, only the fields beatfit reads, in the shape of the contract's
    version 0.2.0; never over an existing file."""
    digest = hashlib.sha256(song.read_bytes()).hexdigest()
    document: dict[str, object] = {
        "contract_version": CONTRACT_VERSION,
        "song": {"file": str(song), "sha256": digest},
        "beats_s": list(found.beats_s),
        "downbeats_s": list(found.downbeats_s),
    }
    method: dict[str, object] = {"beats": found.tool}
    if found.hits_s:
        document["hits_s"] = list(found.hits_s)
        document["hits_share"] = share
        method["hits"] = TOOL
    document["method"] = method
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
    except FileExistsError as error:
        raise BeatsError(f"{out} exists; ffkit never overwrites, name a new file") from error
