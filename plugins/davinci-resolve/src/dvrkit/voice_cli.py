"""The dvr-voice command line: does each voiced line of a manifest sound like its character?"""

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
from dvrkit.transcribe_check import Separation, TakeSeparation
from dvrkit.vocals import SEPARATION_MODEL, DemucsSeparator
from dvrkit.voice_check import VoiceCheck, VoiceOutcome
from dvrkit.voice_embedding import EMBEDDING_MODEL, EcapaEmbedder, SpeechTrimmer
from dvrkit.voice_identity import (
    LOW_CONFIDENCE_S,
    MAX_REFERENCES,
    SIMILARITY_MIN,
    VOICE_DRIFT,
    VoiceJudge,
)

PROG = "dvr-voice"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Embeds each scripted voice line of an assembly manifest, and each lip-sync "
        "take, with the speaker model "
        f"{EMBEDDING_MODEL} from the per-user weights cache (fetched on first use) and compares it "
        "with the reference lines given for its speaker_id, a centroid of up to "
        f"{MAX_REFERENCES}. Speech is cut out of every file with the same voice detector first. A "
        f"line below a cosine of {SIMILARITY_MIN} is reported as {VOICE_DRIFT}; a line with under "
        f"{LOW_CONFIDENCE_S:g} s of speech is printed and not judged. Timbre only, not delivery, "
        "and the bar is measured on local pairs, UNTESTED beyond them. The check only warns: the "
        "exit status is 0 when every line was compared, whatever it found, 1 when a line could not "
        "be, 2 when nothing was written.",
    )
    parser.add_argument("manifest", type=Path, help="the assembly manifest whose lines to compare")
    parser.add_argument(
        "--reference",
        action="append",
        required=True,
        type=_reference,
        metavar="SPEAKER=FILE",
        help="a reference line of the speaker with that speaker_id; repeat it for more lines",
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="JSON report to write; must not exist"
    )
    parser.add_argument(
        "--separate",
        action="store_true",
        help=f"draw the voice out of each lip-sync take with {SEPARATION_MODEL} before it is "
        "embedded, so the room and music under the speech do not count",
    )
    return parser


def _reference(text: str) -> tuple[str, Path]:
    speaker, separator, file = text.partition("=")
    if not separator or not speaker.strip() or not file.strip():
        raise argparse.ArgumentTypeError(f"expected SPEAKER=FILE, got {text!r}")
    path = Path(file)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"the reference line {path} is not a file")
    return speaker.strip(), path


def _separation() -> Separation:
    return TakeSeparation(DemucsSeparator.cached())


def _judge() -> VoiceJudge:
    return VoiceJudge(SpeechTrimmer(), EcapaEmbedder.cached())


def execute(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    references: dict[str, list[Path]] = {}
    for speaker, path in args.reference:
        references.setdefault(speaker, []).append(path)
    try:
        check = VoiceCheck(
            ManifestChecker.bundled(),
            _judge,
            _separation if args.separate else None,
        )
        outcome = check.run(args.manifest, references, args.out)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    out.writelines(_report(outcome, args.out))
    return 1 if outcome.not_checked else 0


def _report(outcome: VoiceOutcome, written: Path) -> list[str]:
    lines = []
    for item in outcome.results:
        score = item.score
        if score.low_confidence:
            verdict = f"low confidence, {score.speech_s:.1f} s of speech, not judged"
        else:
            verdict = VOICE_DRIFT if score.code else "same voice"
        said = f"{item.label} as {item.speaker}: cosine {score.similarity:.2f} ({item.source})"
        lines.append(f"{said}: {verdict}\n")
    lines += [f"not compared: {item.subject} {item.reason}\n" for item in outcome.not_checked]
    lines.append(
        f"wrote {written}: {len(outcome.results)} line(s) compared, "
        f"{len(outcome.drifting)} {VOICE_DRIFT}; the bar is {SIMILARITY_MIN} (UNTESTED beyond "
        "local pairs)\n"
    )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
