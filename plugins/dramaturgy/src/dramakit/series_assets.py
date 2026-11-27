"""`series library add KIND FILE`: records music, sounds, footage, graphics and voices made once for
a series. The numbers an episode relies on (length, loudness, size, rate, alpha) are measured from
the file here, never typed."""

from __future__ import annotations

import argparse
import logging
import re
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import Final, TextIO

from dramakit.cli import EXIT_OK, Command
from dramakit.footage_files import Unhashable, digest_of
from dramakit.media_facts import MediaFacts, integrated_loudness, media_facts
from dramakit.media_probe import ProbeUnavailable, UnreadableMedia
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_library import append_entry, file_entry
from dramakit.series_loader import SeriesBibleError
from dramakit.series_terms import GraphicKind, MusicRole, SoundKind, VoiceOrigin
from dramakit.series_write import Approval

LOG = logging.getLogger(__name__)

_SIZE: Final = re.compile(r"([0-9]+)x([0-9]+)")
# Options that go back into the typed command of the log, with those that may repeat.
_SINGLE: Final = (
    *("id", "sha256", "made_by", "role", "rights", "item_kind", "place", "size"),
    *("character", "profile", "origin", "embedding", "reference_line"),
)
_REPEATED: Final = ("shows", "field")


def library_action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="library_action", required=True, metavar="action")
        add = actions.add_parser(
            "add",
            help="record a file made once",
            description=(
                "Record a file made once for the series, by its path from the bible and the "
                "sha256 of its bytes. The file stays where it is. Length, loudness, picture size, "
                "frame rate and alpha are measured with ffprobe and ffmpeg. Exit status 0 when "
                "the file is recorded, 2 when it cannot be."
            ),
        )
        kinds = add.add_subparsers(dest="asset", required=True, metavar="kind")
        for name, summary, option_maker, record in _KINDS:
            leaf = kinds.add_parser(name, help=summary, description=summary)
            leaf.add_argument("--id", required=True, help="the id an episode names it by")
            leaf.add_argument("--made-by", help="what made it, such as a plan and its request id")
            option_maker(leaf)
            add_words(leaf)
            add_series(leaf)
            leaf.set_defaults(handler=_handler(context, record))

    return Command("library", "record the music, sounds, footage, graphics and voices", configure)


def _file_arguments(leaf: argparse.ArgumentParser) -> None:
    leaf.add_argument("file", help="the file, which stays where it is")
    leaf.add_argument(
        "--sha256", help="the digest the file is expected to have; a different one is refused"
    )


def _music_options(leaf: argparse.ArgumentParser) -> None:
    _file_arguments(leaf)
    leaf.add_argument(
        "--role",
        required=True,
        choices=[each.value for each in MusicRole],
        help="theme (returns across episodes), sting or bed",
    )
    leaf.add_argument("--rights", help="what the series may do with it, such as a licence")


def _sound_options(leaf: argparse.ArgumentParser) -> None:
    _file_arguments(leaf)
    leaf.add_argument(
        "--kind",
        dest="item_kind",
        required=True,
        choices=[each.value for each in SoundKind],
        help="a sound effect or an ambience",
    )
    leaf.add_argument("--place", help="the place of the bible an ambience belongs to")


def _footage_options(leaf: argparse.ArgumentParser) -> None:
    _file_arguments(leaf)
    leaf.add_argument(
        "--shows",
        action="append",
        default=[],
        metavar="ID",
        help="a place or subject of the bible the footage shows; repeat for more",
    )
    leaf.add_argument(
        "--graded",
        action="store_true",
        help="the footage already carries its grade, so the series look is not laid over it",
    )


def _graphic_options(leaf: argparse.ArgumentParser) -> None:
    _file_arguments(leaf)
    leaf.add_argument(
        "--kind",
        dest="item_kind",
        required=True,
        choices=[each.value for each in GraphicKind],
        help="a logo, or a title template whose text slots an overlay fills",
    )
    leaf.add_argument(
        "--field",
        action="append",
        default=[],
        metavar="SLOT",
        help="a text slot of a title template, in fill order; repeat for more",
    )
    leaf.add_argument(
        "--size",
        metavar="WxH",
        help="the frame a title template was built for; a logo is measured",
    )


def _voice_options(leaf: argparse.ArgumentParser) -> None:
    leaf.add_argument("--character", required=True, help="the character of the bible it voices")
    leaf.add_argument(
        "--embedding", metavar="FILE", help="the speaker embedding file the speech model reads"
    )
    leaf.add_argument(
        "--profile", required=True, help="the speech profile it is for, such as qwen3_tts"
    )
    leaf.add_argument(
        "--origin",
        required=True,
        choices=[each.value for each in VoiceOrigin],
        help="designed from a description, cloned from a real person's voice (the character must "
        "carry a person, whose consent the clone needs), or a preset voice of a speech service",
    )
    leaf.add_argument(
        "--reference-line",
        metavar="FILE",
        help="a spoken line of this voice the owner approved, kept to compare later lines with",
    )


def _handler(
    context: SeriesContext,
    record: Callable[[argparse.Namespace, Path], tuple[str, dict[str, object]]],
) -> Callable[[argparse.Namespace, TextIO, TextIO], int]:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        approval = Approval(command=_typed(args), words=args.words, at=context.now())
        bible_path = bible_in(args)
        if hasattr(args, "file"):
            _expect_digest(Path(args.file), args.sha256)
        summary, entry = record(args, bible_path)
        written = append_entry(bible_path, args.asset, entry, approval)
        LOG.info("recorded %s %s in %s", args.asset, entry["id"], written.series_id)
        out.write(summary + "\n")
        return EXIT_OK

    return handle


def _expect_digest(file: Path, expected: str | None) -> None:
    if expected is None:
        return
    try:
        found = digest_of(file)
    except Unhashable as problem:
        raise SeriesBibleError(f"the file {problem}") from problem
    if found != expected:
        raise SeriesBibleError(f"{file} has the sha256 {found}, not the {expected} that was given")


def _base(args: argparse.Namespace, bible_path: Path) -> dict[str, object]:
    return {
        "id": args.id,
        **file_entry(Path(args.file), bible_path),
        **({} if args.made_by is None else {"made_by": args.made_by}),
    }


def _measured(file: Path, doing: str) -> MediaFacts:
    try:
        return media_facts(file)
    except (UnreadableMedia, ProbeUnavailable) as error:
        raise SeriesBibleError(f"{doing} {file} cannot be recorded: {error}") from error


def _sound_length(facts: MediaFacts, file: Path, doing: str) -> float:
    if not facts.has_audio:
        raise SeriesBibleError(f"{doing} {file} cannot be recorded: it has no sound")
    if facts.length_s is None:
        raise SeriesBibleError(f"{doing} {file} cannot be recorded: it has no length")
    return facts.length_s


def _music(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    file = Path(args.file)
    length = _sound_length(_measured(file, "the music"), file, "the music")
    try:
        loudness = integrated_loudness(file)
    except (UnreadableMedia, ProbeUnavailable) as error:
        raise SeriesBibleError(f"the music {file} cannot be recorded: {error}") from error
    entry = {
        **_base(args, bible_path),
        "role": args.role,
        "length_s": length,
        "loudness_lufs": loudness,
        **({} if args.rights is None else {"rights": args.rights}),
    }
    summary = f"recorded the music {args.id}: {entry['file']}, {args.role}, {length:.2f} s, "
    return summary + f"{loudness:.1f} LUFS", entry


def _sound(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    file = Path(args.file)
    length = _sound_length(_measured(file, "the sound"), file, "the sound")
    entry = {
        **_base(args, bible_path),
        "kind": args.item_kind,
        "length_s": length,
        **({} if args.place is None else {"place": args.place}),
    }
    return f"recorded the sound {args.id}: {entry['file']}, {args.item_kind}, {length:.2f} s", entry


def _footage(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    file = Path(args.file)
    facts = _measured(file, "the footage")
    if facts.picture is None or facts.length_s is None:
        raise SeriesBibleError(f"the footage {file} cannot be recorded: it is not a moving picture")
    picture = facts.picture
    entry = {
        **_base(args, bible_path),
        "length_s": facts.length_s,
        "size": {"width": picture.width, "height": picture.height},
        "fps": picture.fps,
        "has_audio": facts.has_audio,
        **({"shows": list(args.shows)} if args.shows else {}),
        **({"graded": True} if args.graded else {}),
    }
    sound = "with sound" if facts.has_audio else "silent"
    shape = f"{picture.width}x{picture.height} at {picture.fps:g} fps"
    return (
        f"recorded the footage {args.id}: {entry['file']}, {facts.length_s:.2f} s, {shape}, "
        + sound,
        entry,
    )


def _graphic(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    if args.item_kind == GraphicKind.LOGO.value:
        return _logo(args, bible_path)
    return _template(args, bible_path)


def _logo(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    file = Path(args.file)
    if args.field or args.size:
        raise SeriesBibleError(
            "a logo is measured and has no text slot; --field and --size are for a title template"
        )
    picture = _measured(file, "the logo").picture
    if picture is None:
        raise SeriesBibleError(f"the logo {file} cannot be recorded: it has no picture")
    entry = {
        **_base(args, bible_path),
        "kind": args.item_kind,
        "alpha": picture.alpha,
        "size": {"width": picture.width, "height": picture.height},
    }
    alpha = "with alpha" if picture.alpha else "without alpha"
    return (
        f"recorded the logo {args.id}: {entry['file']}, {picture.width}x{picture.height}, {alpha}",
        entry,
    )


def _template(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    found = None if args.size is None else _SIZE.fullmatch(args.size)
    if found is None:
        raise SeriesBibleError(
            f"a title template needs --size as WIDTHxHEIGHT, such as 1920x1080 (got {args.size!r})"
        )
    if not args.field:
        raise SeriesBibleError("a title template needs at least one --field, its text slot")
    width, height = int(found[1]), int(found[2])
    entry = {
        **_base(args, bible_path),
        "kind": args.item_kind,
        # A title is laid over a picture, so its template always carries transparency.
        "alpha": True,
        "size": {"width": width, "height": height},
        "fields": list(args.field),
    }
    slots = ", ".join(args.field)
    return (
        f"recorded the title template {args.id}: {entry['file']}, {width}x{height}, slots {slots}",
        entry,
    )


def _voice(args: argparse.Namespace, bible_path: Path) -> tuple[str, dict[str, object]]:
    if args.embedding is None and args.reference_line is None:
        raise SeriesBibleError("a voice needs --embedding or --reference-line, at least one file")
    entry: dict[str, object] = {
        "id": args.id,
        "character": args.character,
        "profile": args.profile,
        "origin": args.origin,
        **({} if args.made_by is None else {"made_by": args.made_by}),
    }
    if args.embedding is not None:
        entry["embedding"] = file_entry(Path(args.embedding), bible_path)
    if args.reference_line is not None:
        line = Path(args.reference_line)
        _sound_length(_measured(line, "the reference line"), line, "the reference line")
        entry["reference_line"] = file_entry(line, bible_path)
    return f"recorded the voice {args.id}: {args.character}, {args.profile}, {args.origin}", entry


def _typed(args: argparse.Namespace) -> str:
    typed = ["dramakit", "series", "library", "add", args.asset]
    typed += [args.file] if hasattr(args, "file") else []
    for option in _SINGLE:
        value = getattr(args, option, None)
        if value is not None:
            flag = "kind" if option == "item_kind" else option
            typed += [f"--{flag.replace('_', '-')}", value]
    for option in _REPEATED:
        for value in getattr(args, option, None) or []:
            typed += [f"--{option}", value]
    if getattr(args, "graded", False):
        typed.append("--graded")
    return shlex.join(typed)


_KINDS: Final = (
    ("music", "a theme, a sting or a bed", _music_options, _music),
    ("sounds", "a sound effect or an ambience", _sound_options, _sound),
    ("footage", "footage episodes cut in again", _footage_options, _footage),
    ("graphics", "a logo or a title template", _graphic_options, _graphic),
    (
        "voices",
        "the voice of a character, as an embedding file or an approved line",
        _voice_options,
        _voice,
    ),
)
