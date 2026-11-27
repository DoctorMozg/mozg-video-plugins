"""The `ffkit viewing` command."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from ffkit.captionrun import speech_options
from ffkit.errors import FfkitError
from ffkit.probe import FfprobeProber
from ffkit.transcribe import Transcriber
from ffkit.viewing import DOCUMENT_NAME, FilmViewer, ViewingSchema

EXIT_OK = 0


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    viewing = commands.add_parser(
        "viewing",
        help="the words and picture sheets of a finished film, for a blind viewer",
        description="Transcribe the soundtrack of a finished film (the mix, so speech that music "
        "covers is lost as a viewer would lose it) and cut its picture into contact sheets of "
        "4x3 frames, one frame per second, each with its time. Writes OUT/viewing.json "
        "(film-viewing contract) and OUT/sheets/sheet-NN.jpg; nothing is overwritten.",
    )
    viewing.add_argument("master", type=Path, help="the finished film, with picture and sound")
    viewing.add_argument("--out", type=Path, required=True, help="the folder to write into")
    speech_options(viewing)


def run(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if not args.master.is_file():
        raise FfkitError(f"film not found: {args.master}")
    viewer = FilmViewer(
        Transcriber(args.model, args.language, download=args.download_model),
        FfprobeProber(),
        ViewingSchema(),
    )
    done = viewer.view(args.master, args.out)
    out.write(
        f"viewing: {done.path} ({done.duration_s:.1f} s, {done.words} words in "
        f"{done.language or 'an unknown language'}, {done.sheets} sheets)\n"
        f"next: dramakit viewer view KEY {args.out / DOCUMENT_NAME} ROUND/ (dramaturgy)\n"
    )
    return EXIT_OK
