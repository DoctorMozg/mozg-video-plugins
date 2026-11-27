"""The dvr-transcribe command line: a word-level transcript of a media file as JSON, or the
speech check of every scripted voice line of a manifest."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from dvrkit.cli import refuse
from dvrkit.errors import ResolveError
from dvrkit.manifest import ManifestChecker
from dvrkit.speech_score import MIN_JUDGED_WORDS, WORD_ACCURACY_MIN
from dvrkit.take_speech import SileroVoice
from dvrkit.transcribe import (
    CACHED_MODEL,
    DEFAULT_COMPUTE_TYPE,
    DEFAULT_DEVICE,
    Transcriber,
    cached_model_folder,
    require_media,
    require_new_file,
    write_transcript,
)
from dvrkit.transcribe_check import (
    Heard,
    Outcome,
    Separation,
    SpeechCheck,
    TakeSeparation,
    WhisperEars,
    records_for,
)
from dvrkit.validate import require_text
from dvrkit.vocals import SEPARATION_MODEL, DemucsSeparator

PROG = "dvr-transcribe"
DEFAULT_LANGUAGE = "en"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Writes a word-level transcript of a video or audio file as JSON, or with "
        "--check hears every scripted voice line of an assembly manifest and writes a copy of it "
        "with a qc record on each shot whose line was not said as written. The faster-whisper "
        f"model is the folder given with --model, else {CACHED_MODEL} in the per-user weights "
        "cache, fetched on first use. The lip-sync line of a song_sync shot (its take made "
        "against the song) under a music stem is sung: it is heard in the manifest's "
        f"project.vocal_stem, else with --separate in a separation of its take by "
        f"{SEPARATION_MODEL}, else it cannot be told. Any other lip-sync line is heard in its "
        "take, whether its voice stem is made or still planned. When a shot states the planned "
        "place of each of its lip-sync lines, each is heard from where the line before it is "
        "planned to end to where the line after it is planned to start, and a line short of words "
        "there is heard in the whole window too, the better count kept. Digits up to 999 count "
        f"as English number words. A line of fewer than {MIN_JUDGED_WORDS} distinct words is "
        "heard and printed but not judged by its words (measured on one film, UNTESTED beyond "
        "it). Nothing is overwritten. Exit status: 0 the file is written "
        "(with --check, every line was heard and passed or was too short to judge), 1 with --check "
        "the copy is written but a line failed or could not be heard, 2 nothing was written. With "
        "--check it also listens for a voice in every generated take whose own sound plays and is "
        "not meant to speak (ambience or effects): speech there is an invented voice "
        "(speech_in_take), or, when a voice stem says the line the take already speaks, a doubled "
        "line (speech_doubled), each with the seconds, the words heard and the route; the bars "
        "are measured on one series, UNTESTED beyond it.",
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("media", type=Path, nargs="?", help="video or audio file to transcribe")
    source.add_argument(
        "--check", type=Path, metavar="MANIFEST", help="assembly manifest whose voice lines to hear"
    )
    parser.add_argument(
        "--model",
        type=Path,
        help=f"folder of a converted faster-whisper model (default {CACHED_MODEL} from the cache)",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="JSON file to write; must not exist"
    )
    parser.add_argument(
        "--separate",
        action="store_true",
        help=f"with --check, draw the voice of a song_sync take under music out with "
        f"{SEPARATION_MODEL} from the weights cache when the manifest has no vocal stem",
    )
    parser.add_argument(
        "--language",
        default=DEFAULT_LANGUAGE,
        help=f"spoken language as a code such as en or ru (default {DEFAULT_LANGUAGE})",
    )
    parser.add_argument(
        "--device",
        default=DEFAULT_DEVICE,
        help=f"where the model runs; the default {DEFAULT_DEVICE} leaves the GPU to Resolve",
    )
    parser.add_argument(
        "--compute-type",
        default=DEFAULT_COMPUTE_TYPE,
        help=f"CTranslate2 compute type of the model (default {DEFAULT_COMPUTE_TYPE})",
    )
    return parser


def _transcriber(args: argparse.Namespace) -> Transcriber:
    folder = args.model if args.model is not None else cached_model_folder()
    return Transcriber.load(folder, args.device, args.compute_type)


def execute(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Transcribes one file, or checks a manifest; `err` gets the reason when nothing is written."""
    if args.check is not None:
        return _check(args, out, err)
    if args.separate:
        return refuse(PROG, err, ValueError("--separate goes with --check"))
    try:
        # Loading the model takes longer than any of these refusals, so they come first.
        require_new_file(args.out)
        require_media(args.media)
        require_text(args.language, "language")
        transcriber = _transcriber(args)
        segments = transcriber.transcribe(args.media, args.language)
        write_transcript(segments, args.out)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    out.write(f"{args.out}\n")
    return 0


def _separation() -> Separation:
    return TakeSeparation(DemucsSeparator.cached())


def _check(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    try:
        require_text(args.language, "language")
        require_text(args.device, "device")
        require_text(args.compute_type, "compute_type")
        check = SpeechCheck(
            ManifestChecker.bundled(),
            lambda: WhisperEars(_transcriber(args)),
            args.language,
            _separation if args.separate else None,
            SileroVoice,
        )
        outcome = check.run(args.check, args.out)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    out.writelines(_report(outcome, args.out))
    return 0 if outcome.passed else 1


def _verdict(heard: Heard) -> str:
    codes = [str(record["code"]) for record in records_for(heard)]
    window = heard.window
    where = "" if window is None else f" in {window[0]:.2f}-{window[1]:.2f} s"
    found = heard.score
    if not found.judged:
        said = heard.transcript.strip() or "(nothing)"
        short = (
            f"words not judged, {found.distinct_words} under {MIN_JUDGED_WORDS} (UNTESTED); "
            f"heard{where}: {said}"
        )
        return f"{short}: {', '.join(codes)}" if codes else short
    share = f"{found.accuracy:.0%} of the words heard{where}"
    if not codes:
        return f"{share}: passed"
    missed = f" (missed: {', '.join(found.missed)})" if found.missed else ""
    unrecorded = "" if heard.line.shot is not None else "; printed only, since a stem has no qc"
    return f"{share}{missed}: {', '.join(codes)}{unrecorded}"


def _report(outcome: Outcome, written: Path) -> list[str]:
    lines = [f"{heard.line.label}: {_verdict(heard)}\n" for heard in outcome.heard]
    lines += [f"not heard: {item.subject} {item.reason}\n" for item in outcome.unheard]
    lines += [f"shot {item.take.shot_id}: {item.code}: {item.evidence}\n" for item in outcome.takes]
    lines.append(
        f"wrote {written} with {outcome.records} qc record(s); the word bar is "
        f"{WORD_ACCURACY_MIN:.0%} (UNTESTED)\n"
    )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    # Loading a model and transcribing take minutes, so progress is shown without asking.
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
