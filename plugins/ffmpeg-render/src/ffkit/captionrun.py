"""The `ffkit captions` commands: transcribe, cards, check and doctor."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import logging
from pathlib import Path
from typing import Any

from ffkit import captioncheck as checking
from ffkit import islands as speechislands
from ffkit import transcribe as transcribing
from ffkit.assfile import StyleSheet
from ffkit.captionwords import Corrections, load_words, words_document
from ffkit.cards import (
    MAX_CHARS,
    MAX_WORDS,
    PAUSE_S,
    CardCutter,
    CardWriter,
    Window,
    load_no_end,
    load_windows,
    place,
)
from ffkit.cudasearch import CublasFinder, ld_library_path_line
from ffkit.errors import FfkitError
from ffkit.probe import FfprobeProber
from ffkit.reel import ReelPlanner, load_reel
from ffkit.reelwindows import ReelWindows
from ffkit.reframe import write_new
from ffkit.voicecut import VoiceCutter

LOG = logging.getLogger(__name__)

STYLE_DEFAULT = "caption"


def reel_windows(command: argparse.ArgumentParser, what: str) -> None:
    command.add_argument("--reel", type=Path, help=f"a reel edit; uses {what}")
    command.add_argument(
        "--source",
        help="with --reel, the source id the words belong to (needed when the reel has several "
        "sources and the words file names none of them)",
    )


def speech_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--language", help="spoken language code (default: detected)")
    command.add_argument(
        "--model",
        default=transcribing.DEFAULT_MODEL,
        help="a faster-whisper model name or folder; auto: large-v3 on a GPU, small on the CPU "
        "(default: %(default)s)",
    )
    command.add_argument(
        "--download-model",
        action="store_true",
        help="fetch the model from Hugging Face if it is not cached (without it, never)",
    )


def add_parsers(captions: argparse.ArgumentParser) -> None:
    actions = captions.add_subparsers(dest="action", required=True)

    transcribe = actions.add_parser("transcribe", help="word timestamps of a recording")
    transcribe.add_argument("media", type=Path, help="audio or video with the speech")
    transcribe.add_argument("--out", type=Path, required=True, help="the ffkit-words/1 file (new)")
    speech_options(transcribe)

    cards = actions.add_parser("cards", help="cut words into caption cards and write ASS")
    cards.add_argument("words", type=Path, help="an ffkit-words/1 file")
    cards.add_argument("--out", type=Path, required=True, help="the ASS file to write (new)")
    cards.add_argument(
        "--windows",
        type=Path,
        help="[[source_in, source_out], ...] in output order; word times move to output time",
    )
    reel_windows(cards, "the windows of its voiced shots, in place of --windows")
    cards.add_argument(
        "--words-time",
        choices=("source", "output"),
        default="source",
        help="the time the words are in: `source` (moved through the windows) or `output`, as "
        "from transcribing the `captions voice` cut; `output` needs --reel for the picture cuts "
        "(default: %(default)s)",
    )
    cards.add_argument("--corrections", type=Path, help="lines of `wrong -> right`")
    cards.add_argument(
        "--max-words",
        type=int,
        help=f"words a card holds (default: the style's, else {MAX_WORDS})",
    )
    cards.add_argument(
        "--max-chars",
        type=int,
        help=f"characters a card holds, spaces included (default: the style's, else {MAX_CHARS})",
    )
    cards.add_argument(
        "--pause",
        type=float,
        default=PAUSE_S,
        help="seconds of silence that end a card (default: %(default)s)",
    )
    cards.add_argument("--style", default=STYLE_DEFAULT, help="a style of data/text_styles.json")
    cards.add_argument("--highlight", help="the spoken word's colour, #RRGGBB")

    check = actions.add_parser("check", help="re-transcribe the voice and flag cards that differ")
    check.add_argument("ass", type=Path, help="the caption file")
    check.add_argument(
        "--audio",
        type=Path,
        required=True,
        help="the voice before the music is mixed in (the cut voice or a stem), not the final mix",
    )
    check.add_argument("--windows", type=Path, help="set when --audio is the source recording")
    reel_windows(check, "the windows of its voiced shots, when --audio is the source recording")
    check.add_argument("--corrections", type=Path, help="the same file the cards were made with")
    speech_options(check)

    found = speechislands.Detection()
    islands = actions.add_parser(
        "islands", help="speech islands between silences, with the words inside each"
    )
    islands.add_argument("media", type=Path, help="audio or video with the speech")
    islands.add_argument("--words", type=Path, help="an ffkit-words/1 file of the same recording")
    islands.add_argument("--out", type=Path, help="the ffkit-islands/1 file (new); else printed")
    for name, text in {
        "highpass_hz": "high-pass filter before detection",
        "lowpass_hz": "low-pass filter before detection",
        "noise_db": "level below which sound counts as silence",
        "min_silence_s": "shortest silence that splits two islands",
    }.items():
        islands.add_argument(
            f"--{name.replace('_', '-')}",
            type=float,
            default=getattr(found, name),
            help=f"{text}; measured once, UNTESTED elsewhere (default: %(default)s)",
        )

    voice = actions.add_parser("voice", help="the output-time voice of a reel edit, no music")
    voice.add_argument("reel", type=Path, help="a reel edit (ffkit-reel/1), left untouched")
    voice.add_argument("--out", type=Path, required=True, help="the WAV to write (new)")

    actions.add_parser("doctor", help="whether faster-whisper runs here, and on which device")


def run_captions(args: argparse.Namespace) -> tuple[int, list[str]]:
    """The exit status and the lines for standard output."""
    handler = {
        "transcribe": _transcribe,
        "cards": _cards,
        "check": _check,
        "islands": _islands,
        "voice": _voice,
        "doctor": _doctor,
    }[args.action]
    return handler(args)


def _transcriber(args: argparse.Namespace) -> transcribing.Transcriber:
    return transcribing.Transcriber(args.model, args.language, download=args.download_model)


def _transcribe(args: argparse.Namespace) -> tuple[int, list[str]]:
    if not args.media.is_file():
        raise FfkitError(f"media not found: {args.media}")
    result = _transcriber(args).transcribe(args.media)
    if not result.words:
        raise FfkitError(f"no speech was found in {args.media}")
    write_new(
        args.out,
        words_document(
            result.words,
            language=result.language,
            model=result.model,
            device=result.device,
            compute_type=result.compute_type,
            source=args.media.name,
        ),
    )
    LOG.info(
        "%d words, language %s, %s on %s",
        len(result.words),
        result.language,
        result.model,
        result.device,
    )
    return 0, [str(args.out)]


def _corrected(words: list[Any], path: Path | None, lines: list[str]) -> list[Any]:
    if path is None:
        return words
    corrected, unmatched = Corrections.read(path).apply(words)
    for rule in unmatched:
        lines.append(f"correction on line {rule.line} matched nothing: {' '.join(rule.wrong)}")
    return corrected


def _windows(
    args: argparse.Namespace,
    tag: object,
    words: list[Any] | None = None,
    notes: list[str] | None = None,
) -> tuple[list[Window] | None, list[float]]:
    if args.windows and args.reel:
        raise FfkitError("give --windows or --reel, not both")
    if args.windows:
        return load_windows(args.windows), []
    if args.reel:
        edit = load_reel(args.reel)
        plan = ReelPlanner(FfprobeProber(), with_captions=False).plan(edit)
        found = ReelWindows(edit, plan)
        words_of = tag if isinstance(tag, str) else None
        if words is not None and notes is not None:
            notes.extend(
                f"warning: {line}" for line in found.silenced(words, words_of, args.source)
            )
        return found.for_words(words_of, args.source), found.cuts()
    return None, []


def _output_time(
    args: argparse.Namespace, words: list[Any], notes: list[str]
) -> tuple[list[Any], list[float]]:
    """The words that lie in a voiced shot, and the picture cuts."""
    if args.reel is None or args.windows:
        raise FfkitError("--words-time output takes --reel, for the picture cuts, and no --windows")
    edit = load_reel(args.reel)
    found = ReelWindows(edit, ReelPlanner(FfprobeProber(), with_captions=False).plan(edit))
    kept, dropped = found.in_voice(words)
    if dropped:
        heard = ", ".join(f"{word.text!r} at {word.start:.2f} s" for word in dropped)
        notes.append(f"warning: {len(dropped)} word(s) outside every voiced shot dropped: {heard}")
    return kept, found.cuts()


def _cards(args: argparse.Namespace) -> tuple[int, list[str]]:
    words, header = load_words(args.words)
    notes: list[str] = []
    words = _corrected(words, args.corrections, notes)
    windows: list[Window] | None
    if args.words_time == "output":
        words, cuts = _output_time(args, words, notes)
        windows = None
    else:
        windows, cuts = _windows(args, header.get("source"), words, notes)
    sheet = StyleSheet.load()
    style = sheet.get(args.style)
    cutter = CardCutter(
        args.max_words or style.card_max_words or MAX_WORDS,
        args.max_chars or style.card_max_chars or MAX_CHARS,
        args.pause,
        cuts,
        load_no_end(header.get("language")),
    )
    cards = cutter.cut(
        place(words, windows),
        {number: each.output_end for number, each in enumerate(windows or [])} or None,
    )
    if not cards:
        raise FfkitError("no word is left to caption; check the windows and the words file")
    CardWriter(sheet, style, args.highlight).write(cards).write_new(args.out)
    notes.append(f"{len(cards)} cards from {len(words)} words")
    return 0, [*notes, str(args.out)]


def _islands(args: argparse.Namespace) -> tuple[int, list[str]]:
    detection = speechislands.Detection(
        args.highpass_hz, args.lowpass_hz, args.noise_db, args.min_silence_s
    )
    duration = FfprobeProber().probe(args.media).duration_s
    found = speechislands.IslandFinder(detection).find(args.media, duration)
    words = load_words(args.words)[0] if args.words else []
    held, outside = speechislands.attach_words(found, words)
    document = speechislands.islands_document(
        held,
        outside,
        source=args.media.name,
        duration_s=duration or 0.0,
        detection=detection,
        words_file=args.words.name if args.words else None,
    )
    lines = [f"{len(held)} islands in {duration:.1f} s"]
    if args.words:
        lines.append(f"{len(words) - len(outside)} of {len(words)} words inside an island")
        lines += [
            f"outside every island: {each.text!r} at {each.start:.2f}-{each.end:.2f}"
            for each in outside
        ]
    if args.out is None:
        return 0, [*lines, json.dumps(document, indent=1)]
    write_new(args.out, document)
    return 0, [*lines, str(args.out)]


def _voice(args: argparse.Namespace) -> tuple[int, list[str]]:
    edit = load_reel(args.reel)
    plan = ReelPlanner(FfprobeProber(), with_captions=False).plan(edit)
    VoiceCutter(ReelWindows(edit, plan), plan).write(args.out)
    return 0, [str(args.out)]


def _check(args: argparse.Namespace) -> tuple[int, list[str]]:
    if not args.audio.is_file():
        raise FfkitError(f"audio not found: {args.audio}")
    cards = checking.read_cards(args.ass)
    heard = _transcriber(args).transcribe(args.audio).words
    # Which rules matched was reported by `cards`; a second model hears other words.
    heard = _corrected(heard, args.corrections, [])
    windows, _ = _windows(args, args.audio.name)
    heard = [each.word for each in place(heard, windows)]
    flags = checking.compare(cards, heard)
    return (1 if flags else 0), [checking.report(flags, len(cards))]


def _doctor(args: argparse.Namespace) -> tuple[int, list[str]]:
    try:
        transcribing.need_whisper()
    except FfkitError as error:
        return 1, [f"faster-whisper: missing ({error})"]
    version = importlib.metadata.version("faster-whisper")
    devices = transcribing.cuda_device_count()
    lines = [f"faster-whisper {version}: imports"]
    if devices == 0:
        lines.append("device: cpu (int8); no CUDA device is visible")
    elif transcribing.cuda_library_loads():
        lines.append(f"device: gpu ({devices} visible, float16); {transcribing.CUDA_LIBRARY} loads")
    else:
        lines.append(
            f"device: cpu (int8); {devices} GPU visible but {transcribing.CUDA_LIBRARY} does not "
            "load; install the CUDA 12 cuBLAS runtime to use it"
        )
        lines += _cublas_hints()
    return 0, lines


# Checked with corrupt library files; a real cuBLAS with broken dependencies is UNTESTED.
def _cublas_hints() -> list[str]:
    usable, broken = CublasFinder().find()
    if not usable and not broken:
        return [f"no {transcribing.CUDA_LIBRARY} found in the usual places; nothing was installed"]
    lines = []
    if usable:
        lines.append(f"{transcribing.CUDA_LIBRARY} found; run ffkit with this line set:")
        lines += [f"  {ld_library_path_line(folder)}" for folder in usable]
    lines += [f"  found but does not load in a fresh Python: {folder}" for folder in broken]
    return lines
