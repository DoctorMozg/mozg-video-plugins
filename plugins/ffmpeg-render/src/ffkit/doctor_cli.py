"""The `ffkit doctor weights` command: what the shared weights cache holds, and a fetch."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from ffkit.errors import DependencyError
from ffkit.weights import FileLook, Model, WeightsCache, WeightsError, pinned_model, weights_dir

LOG = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_WRONG_FILE = 1
# The pinned models this plugin reads; the pins file also holds the ones other plugins read.
MODELS = ("beat-this-final0", "yunet-2023mar")


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    doctor = commands.add_parser("doctor", help="check the models and tools ffkit reads")
    actions = doctor.add_subparsers(dest="doctor_command", required=True)
    weights = actions.add_parser(
        "weights",
        help="list the pinned models and what the weights cache holds; --fetch fetches one",
        description="List each model ffkit reads, its licence and what the per-user weights cache "
        "holds of it (sizes only; every use checks the file). --fetch NAME fetches the missing "
        "files of one model now: the pinned file only, checked by size and SHA-256 before it is "
        "kept. The cache is shared with the davinci-resolve plugin, so either plugin fills it "
        "for both. Exit status: 0 nothing wrong, 1 a file in the cache is not the pinned one.",
    )
    weights.add_argument("--fetch", metavar="NAME", help=f"fetch this model ({', '.join(MODELS)})")


def _state(looks: tuple[FileLook, ...]) -> str:
    states = {look.state for look in looks}
    return "present" if states == {"present"} else ", ".join(sorted(states))


def _line(model: Model, looks: tuple[FileLook, ...]) -> str:
    folder = looks[0].path.parent
    return (
        f"{model.name}: {_state(looks)}, {model.total_bytes / 1e6:.0f} MB in {folder}; "
        f"{model.licence} ({model.licence_url}); for {model.use}"
    )


def run_weights(
    args: argparse.Namespace,
    out: TextIO,
    cache: Callable[[], WeightsCache] = lambda: WeightsCache(weights_dir()),
) -> int:
    try:
        shelf = cache()
        if args.fetch is not None:
            return _fetch(shelf, args.fetch, out)
        wrong = False
        for name in MODELS:
            model = pinned_model(name)
            looks = shelf.look(model, hashed=False)
            wrong = wrong or any(look.state not in ("present", "absent") for look in looks)
            out.write(_line(model, looks) + "\n")
    except WeightsError as error:
        raise DependencyError(str(error)) from error
    return EXIT_WRONG_FILE if wrong else EXIT_OK


def _fetch(shelf: WeightsCache, name: str, out: TextIO) -> int:
    if name not in MODELS:
        raise DependencyError(f"ffkit reads {', '.join(MODELS)}, not {name!r}")
    folder: Path = shelf.ensure(pinned_model(name))
    LOG.info("model %s is in %s", name, folder)
    out.write(f"{name}: present in {folder}\n")
    return EXIT_OK
