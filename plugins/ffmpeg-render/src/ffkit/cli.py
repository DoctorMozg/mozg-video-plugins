"""The `ffkit` command line: render, plan and verify, each taking the bound manifest."""

from __future__ import annotations

import argparse
import json
import logging
import math
import shlex
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Any, TextIO

from ffkit import captionrun, cuts_cli, doctor_cli, keepout, music_cli, pagepreview, viewing_cli
from ffkit import transitions as suggesting
from ffkit.adgraphics import ad_entries
from ffkit.beatdefaults import TRACKERS, FitOptions
from ffkit.captionplaces import CaptionPlaces, PlacesError, load_places
from ffkit.cdp import find_chrome, gl_mode
from ffkit.colour import DEFAULT_STRENGTH
from ffkit.compose import (
    CACHE_FOLDER,
    ComposerTools,
    GraphicOverlay,
    GraphicsComposer,
    PreparedGraphic,
    load_spec,
)
from ffkit.cube import DEFAULT_SIZE, write_cube
from ffkit.effects import Catalogue, effect_row, load_selections, missing_filters
from ffkit.errors import FfkitError, GraphicsError, PlanError
from ffkit.fonts import (
    FONTS_DIR,
    FontError,
    FontFolder,
    FontGuard,
    isolated_env,
    last_event_end_s,
    load_roster,
)
from ffkit.grade import load_grades
from ffkit.graph import Graph, compile_plan
from ffkit.graphics import GraphicsRenderer, PageJob
from ffkit.looks import LOOKS, get_look
from ffkit.manifest import Manifest, load_manifest
from ffkit.manifestcaptions import burned_captions
from ffkit.matching import ShotMatcher
from ffkit.matching import report_text as match_text
from ffkit.mediarun import ToolError, run_tool
from ffkit.montage import describe_lengths
from ffkit.plan import CUT_FADE_S, Planner, RenderPlan, UnusableVoice
from ffkit.probe import FfprobeProber
from ffkit.receipt import RenderInputs, RenderReceipt
from ffkit.reel import REEL_CUT_FADE_S, ReelPlanner, is_reel_file, load_reel
from ffkit.reframe import SAMPLE_FPS, Reframer, read_scan_cuts, write_new
from ffkit.reframe_film import MAP_NAME, FilmReframer, parse_shot_box
from ffkit.reframe_path import load_reframes
from ffkit.reframe_track import SUBJECTS, Box, FitSettings, parse_aspect, parse_box
from ffkit.render import DEFAULT_REVIEW_CRF, MASTERS, Renderer, choose_outputs, series_folder
from ffkit.render_checks import checks_for
from ffkit.sampling import FrameSampler
from ffkit.scandata import ScanError
from ffkit.songgrid import load_song_grid
from ffkit.takegain import load_take_gains
from ffkit.templates import resolve_template, template_name
from ffkit.texture import Texture, parse_texture
from ffkit.timecode import exact_rate
from ffkit.titles import DEFAULT_FONT
from ffkit.verify import (
    Finding,
    Verifier,
    card_windows,
    check_logo_sizes,
    has_errors,
    report_json,
    report_text,
)

LOG = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
PROG = "ffkit"


class PreflightError(PlanError):
    def __init__(self, code: str, message: str, next_action: str) -> None:
        super().__init__(message)
        self.code = code
        self.next_action = next_action


@dataclass(frozen=True)
class PreparedRender:
    plan: RenderPlan
    manifest: Manifest | None
    entries: list[dict[str, Any]]
    places: CaptionPlaces | None
    composer: GraphicsComposer
    graphics: tuple[PreparedGraphic, ...]
    graph: Graph


def _rate(text: str) -> Fraction:
    try:
        return Fraction(text) if "/" in text else exact_rate(float(text))
    except (ValueError, ZeroDivisionError) as error:
        raise argparse.ArgumentTypeError(f"not a frame rate: {text!r}") from error


def _size(text: str) -> tuple[int, int]:
    width, _, height = text.partition("x")
    if not (width.isdecimal() and height.isdecimal() and int(width) > 0 and int(height) > 0):
        raise argparse.ArgumentTypeError(f"size must be WIDTHxHEIGHT, got {text!r}")
    return int(width), int(height)


def _box_argument(text: str) -> Box:
    try:
        return parse_box(text)
    except FfkitError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _shot_box_argument(text: str) -> tuple[str, Box]:
    try:
        return parse_shot_box(text)
    except FfkitError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG, description="Render a film from its bound manifest with ffmpeg alone."
    )
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="log decisions (-vv: debug)"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def with_manifest(
        name: str, help_text: str, shared: argparse.ArgumentParser | None = None
    ) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_text, parents=[shared] if shared else [])
        command.add_argument(
            "manifest", type=Path, help="the bound assembly manifest, or a reel edit (ffkit-reel/1)"
        )
        command.add_argument("--grades", type=Path, help="JSON of a grade per shot")
        command.add_argument(
            "--caption-places",
            type=Path,
            help="JSON moving manifest captions by shot or cue: position top|bottom, margin_v",
        )
        command.add_argument(
            "--texture", help="texture over the whole film: a preset name or a JSON object"
        )
        command.add_argument("--font", type=Path, default=DEFAULT_FONT, help="font of title cards")
        command.add_argument(
            "--effects", type=Path, help="JSON of effects keyed by shot id or joint (a>b)"
        )
        command.add_argument(
            "--take-gain",
            type=Path,
            help="JSON of dB added to the own sound of a take, keyed by shot id",
        )
        command.add_argument(
            "--reframe",
            type=Path,
            help="JSON of a crop path file or a fixed x, y, w, h per shot id (or *)",
        )
        command.add_argument(
            "--cut-fade-ms",
            type=float,
            help="fade of the take sound at a hard cut, 0 for none "
            f"(default: {CUT_FADE_S * 1000:g}, a reel edit: {REEL_CUT_FADE_S * 1000:g})",
        )
        return command

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--master",
        choices=MASTERS,
        default="prores",
        help="master file: ProRes 422 HQ (about 25 MB/s at 1080x1920), a lighter DNxHR LB "
        "(pictures of 256x120 or more), or none, which leaves the review file to verify "
        "(default: %(default)s)",
    )
    shared.add_argument("--graphics", type=Path, help="JSON of graphics to lay over the picture")
    shared.add_argument(
        "--preflight-json",
        action="store_true",
        help="print a tagged JSON preflight result to stderr",
    )
    render = with_manifest(
        "render", "render the master and the review file, then verify them", shared
    )
    render.add_argument("--out", type=Path, required=True, help="folder for the new files")
    render.add_argument("--name", help="base name of the files (default: the manifest's name)")
    render.add_argument(
        "--review-crf",
        type=int,
        default=DEFAULT_REVIEW_CRF,
        metavar="N",
        help="x264 quality of the review file, 0 (best) to 51; flat graphics encode small at the "
        "default (default: %(default)s)",
    )
    render.add_argument("--timeout", type=float, help="seconds ffmpeg may run (default: by length)")
    render.add_argument(
        "--graphics-cache",
        type=Path,
        help="folder of rendered graphics, shared by renders (default: OUT/graphics-cache)",
    )
    render.add_argument(
        "--refresh-graphics",
        metavar="SHOTS",
        help="shot ids, comma separated: only their graphics pages render when changed; every "
        "other page reuses its newest clip from the cache even if the page changed since",
    )
    graphics = commands.add_parser("graphics", help="render HTML pages to clips with alpha")
    graphics_commands = graphics.add_subparsers(dest="graphics_command", required=True)
    page = graphics_commands.add_parser("render", help="render one page to a ProRes 4444 clip")
    page.add_argument("page", help="an .html file, or template:NAME")
    page.add_argument("--duration", type=float, help="seconds (default: the page's __duration)")
    page.add_argument("--fps", type=_rate, required=True, help="24, 25, 24000/1001 or 23.976")
    page.add_argument("--size", type=_size, required=True, help="WIDTHxHEIGHT, e.g. 1080x1920")
    page.add_argument("--params", type=Path, help="JSON file read by the page as window.__params")
    page.add_argument("--out", type=Path, required=True, help="the new .mov file")
    pagepreview.add_still_parser(graphics_commands, _size)
    keepout.add_keepout_parser(graphics_commands, _size)
    with_manifest("plan", "preflight and print the filtergraph without rendering", shared)
    scan = commands.add_parser(
        "scan", help="find cuts, action peaks and candidate moments in a long video"
    )
    scan.add_argument("video", type=Path, help="the video to scan; it is only read")
    scan.add_argument(
        "--out", type=Path, default=Path("ffkit-scan"), help="folder for the new files"
    )
    scan.add_argument("--step", type=float, default=0.1, help="seconds per sample (default: 0.1)")
    scan.add_argument("--top", type=int, default=10, help="candidates to keep (default: 10)")
    scan.add_argument(
        "--transcript",
        type=Path,
        help="SRT, VTT, dvr-transcribe JSON or ffkit-words/1: no cut inside a phrase, and the "
        "words that speech mode ranks",
    )
    scan.add_argument(
        "--mode",
        choices=("auto", "speech", "motion"),
        default="motion",
        help="motion ranks by motion and sound peaks; speech adds what is said (needs "
        "--transcript); auto picks speech when the transcript covers 40%% of the video "
        "(default: %(default)s)",
    )
    scan.add_argument(
        "--language",
        help="language of the speech for speech mode, e.g. en (default: the transcript's, else "
        "detected among the shipped word lists); none uses no word list",
    )
    scan.add_argument(
        "--keywords",
        help="comma-separated words to look for in speech mode: names of what is shown",
    )
    scan.add_argument(
        "--keywords-file", type=Path, help="a file of keywords for speech mode, one per line"
    )
    scan.add_argument(
        "--cut-threshold", type=float, default=8.0, help="scdet score of a cut, heuristic"
    )
    scan.add_argument("--min-shot", type=float, default=0.5, help="shortest shot in seconds")
    scan.add_argument(
        "--silence-db", type=float, default=-40.0, help="level below which sound is silence"
    )
    scan.add_argument(
        "--timeout", type=float, help="seconds ffmpeg may run (default: 120 + length)"
    )
    reframe = commands.add_parser(
        "reframe", help="write a crop path that follows the subject of a video (needs OpenCV)"
    )
    reframe.add_argument("video", type=Path, help="the video to analyse")
    reframe.add_argument(
        "--aspect", default="9:16", help="W:H of the window (default: %(default)s)"
    )
    reframe.add_argument("--start", type=float, default=0.0, help="first second to analyse")
    reframe.add_argument("--end", type=float, help="last second to analyse (default: the end)")
    reframe.add_argument(
        "--subject",
        choices=SUBJECTS,
        default="auto",
        help="auto: the most persistent, largest head; action: what moves most; "
        "or the left, right or largest head",
    )
    reframe.add_argument(
        "--max-zoom",
        type=float,
        default=1.0,
        help="tightest crop as a multiple of the full window; 1 keeps full size (default: 1)",
    )
    reframe.add_argument(
        "--box",
        action="append",
        type=_box_argument,
        default=[],
        metavar="T:X,Y,W,H",
        help="follow the thing in this box (source pixels at T seconds); repeat to re-seed",
    )
    reframe.add_argument("--fps", type=float, default=SAMPLE_FPS, help="samples per second")
    reframe.add_argument("--scan", type=Path, help="an ffkit-scan/1 file whose cuts to use")
    reframe.add_argument("--out", type=Path, required=True, help="the new crop path file")
    film = commands.add_parser(
        "reframe-film",
        help="write a crop path for every take of a manifest at another aspect (needs OpenCV)",
    )
    film.add_argument("manifest", type=Path, help="the bound assembly manifest of the master")
    film.add_argument("--aspect", required=True, help="W:H of the version, such as 9:16")
    film.add_argument(
        "--box",
        action="append",
        type=_shot_box_argument,
        default=[],
        metavar="SHOT=T:X,Y,W,H",
        help="follow the thing in this box in the take of SHOT (source pixels at T seconds of "
        "its file), such as the product; repeat to re-seed",
    )
    film.add_argument("--fps", type=float, default=SAMPLE_FPS, help="samples per second")
    film.add_argument(
        "--out", type=Path, required=True, help="the folder for the crop paths and reframe.json"
    )
    beats = commands.add_parser("beats", help="find the beats and downbeats of a song")
    beats.add_argument("song", type=Path, help="the song, any file ffmpeg decodes")
    beats.add_argument("--out", type=Path, required=True, help="the song analysis to write (new)")
    beats.add_argument(
        "--tracker",
        choices=TRACKERS,
        default="auto",
        help="auto: Beat This! when it can run, else the numpy tracker (default: %(default)s)",
    )
    beats.add_argument(
        "--meter", type=int, default=4, help="beats a bar, numpy tracker (default 4)"
    )
    fit = commands.add_parser("beatfit", help="fit the cuts and action of a manifest to a song")
    fit.add_argument("manifest", type=Path, help="the bound assembly manifest, left untouched")
    fit.add_argument(
        "--beats",
        type=Path,
        action="append",
        help="song analysis from `ffkit beats` or `dvr-analyze-music --beats --out`; the first "
        "of several is used",
    )
    fit.add_argument("--scan", type=Path, action="append", default=[], help="an ffkit-scan/1 file")
    fit.add_argument("--out", type=Path, required=True, help="the new manifest to write (new)")
    fit.add_argument("--effects-out", type=Path, help="an effects file for the speed ramps (new)")
    fit.add_argument("--song", type=Path, help="the song audio, to read pace from its energy")
    fit.add_argument("--offset", type=float, help="seconds into the film the song starts at")
    fit.add_argument(
        "--within", type=int, default=FitOptions.within_frames, help="frames a cut may move"
    )
    fit.add_argument(
        "--land-within",
        type=int,
        default=FitOptions.land_frames,
        help="frames a peak may move to reach a beat (default: %(default)s)",
    )
    fit.add_argument("--no-pace", action="store_true", help="leave shot lengths to the manifest")
    captions = commands.add_parser(
        "captions", help="burned-in subtitles: transcribe, cards, check, doctor"
    )
    captionrun.add_parsers(captions)
    trans = commands.add_parser(
        "transitions", help="propose transitions for a reel edit or a bound manifest"
    )
    trans.add_argument("action", choices=["suggest"])
    trans.add_argument(
        "edit", type=Path, help="a reel edit (ffkit-reel/1) or a bound manifest, left untouched"
    )
    trans.add_argument("--beats", type=Path, help="song analysis from `ffkit beats`")
    trans.add_argument("--out", type=Path, help="write the proposals as JSON (new file)")
    defaults = suggesting.Settings()
    for name, text in {
        "lightness_jump": "lightness change that counts as big",
        "colour_jump": "colour distance (dE) across a cut that counts as a jump",
        "zoom_ratio": "incoming over outgoing subject size for a zoom",
        "whip_flow": "frame widths per frame a whip side moves at",
        "seconds_per_transition": "seconds of reel for each designed transition",
    }.items():
        trans.add_argument(
            f"--{name.replace('_', '-')}",
            type=float,
            default=getattr(defaults, name),
            help=f"heuristic: {text} (default: %(default)s)",
        )
    cuts_cli.add_parser(commands)
    doctor_cli.add_parser(commands)
    music_cli.add_parser(commands)
    viewing_cli.add_parser(commands)
    effects = commands.add_parser("effects", help="the catalogue of effects")
    effects.add_argument("action", choices=["list"])
    verify = with_manifest("verify", "check a rendered file against the manifest's plan")
    verify.add_argument("file", type=Path, help="the master or review file to check")
    verify.add_argument("--target-lufs", type=float, help="loudness the file should be near")
    verify.add_argument("--json", action="store_true", help="print the findings as JSON")
    verify.add_argument(
        "--receipt", type=Path, help="verify with the recorded render inputs and options"
    )
    verify.add_argument(
        "--graphics",
        type=Path,
        help="the graphics file of the render, used to locate intentional end cards",
    )

    match = commands.add_parser("match", help="match the shots of each scene to a hero shot")
    match.add_argument("manifest", type=Path, help="the bound assembly manifest")
    match.add_argument("--out", type=Path, required=True, help="folder for the cubes and grades")
    match.add_argument("--hero", help="shot id to match its scene to (default: first of a scene)")
    match.add_argument("--strength", type=float, default=DEFAULT_STRENGTH, help="0 to 1")
    match.add_argument("--look", help="a look name or .cube laid after each match")
    match.add_argument("--font", type=Path, default=DEFAULT_FONT, help="font of title cards")

    look = commands.add_parser("look", help="the named looks")
    actions = look.add_subparsers(dest="look_command", required=True)
    actions.add_parser("list", help="list the looks")
    write = actions.add_parser("write", help="write a look as a .cube that is never overwritten")
    write.add_argument("name", help="a look from `ffkit look list`")
    write.add_argument("out", type=Path, help="the new .cube file")
    write.add_argument("--size", type=int, default=DEFAULT_SIZE, help="points a side")

    fonts = commands.add_parser(
        "fonts", help="the shipped font roster and the font check of ASS files"
    )
    font_actions = fonts.add_subparsers(dest="fonts_command", required=True)
    font_actions.add_parser("list", help="list the shipped fonts by role")
    check = font_actions.add_parser(
        "check", help="check that every font an ASS file names is found"
    )
    check.add_argument("ass", type=Path, help="the .ass file")
    check.add_argument("--fontsdir", type=Path, default=FONTS_DIR, help="folder libass will read")
    check.add_argument(
        "--render", action="store_true", help="also render once and fail on a fallback font"
    )
    return parser


def _texture(args: argparse.Namespace) -> Texture | None:
    if not args.texture:
        return None
    text = args.texture.strip()
    try:
        value = json.loads(text) if text.startswith("{") else text
    except ValueError as error:
        raise PlanError(f"--texture is not valid JSON: {error}") from error
    return parse_texture(value, "--texture")


def _reel_plan(args: argparse.Namespace) -> RenderPlan:
    """A reel edit states its own effects, zoom and fonts, so the side files do not apply."""
    side = {"--grades": args.grades, "--effects": args.effects, "--reframe": args.reframe}
    side["--texture"] = args.texture
    side["--take-gain"] = args.take_gain
    given = [flag for flag, value in side.items() if value]
    if given:
        raise PlanError(
            f"{', '.join(given)} cannot be used with a reel edit: it states them itself"
        )
    fade = REEL_CUT_FADE_S if args.cut_fade_ms is None else args.cut_fade_ms / 1000
    return ReelPlanner(FfprobeProber(), fade).plan(load_reel(args.manifest))


def _plan(
    args: argparse.Namespace,
    manifest: Manifest | None,
    *,
    known_digests: Mapping[Path, str] | None = None,
) -> RenderPlan:
    if manifest is None:
        return _reel_plan(args)
    grades = load_grades(args.grades) if args.grades else None
    catalogue = Catalogue.load()
    selections = load_selections(args.effects, catalogue) if args.effects else None
    reframes = load_reframes(args.reframe) if args.reframe else None
    take_gains = load_take_gains(args.take_gain) if args.take_gain else None
    planner = Planner(
        FfprobeProber(),
        grades,
        args.font,
        selections,
        catalogue,
        cut_fade_s=CUT_FADE_S if args.cut_fade_ms is None else args.cut_fade_ms / 1000,
        texture=_texture(args),
        reframes=reframes,
        take_gains=take_gains,
    )
    plan = planner.plan(manifest, known_digests=known_digests)
    if plan.needs_font and not args.font.is_file():
        raise PlanError(
            f"the font of the title cards is not there: {args.font}; name one with --font"
        )
    return plan


def _lengths(plan: RenderPlan) -> str:
    return describe_lengths([float(piece.frames / plan.rate) for piece in plan.pieces])


def _summary(plan: RenderPlan, graph: Graph) -> str:
    integrity = ""
    if plan.checked_inputs or plan.unchecked_inputs:
        integrity = f"; integrity: {plan.checked_inputs} checked, {plan.unchecked_inputs} unchecked"
    return (
        f"{plan.manifest_id}: {plan.width}x{plan.height} at {plan.rate} fps, {plan.length} frames "
        f"({plan.seconds:.2f} s); {len(plan.pieces)} piece(s), {len(plan.overlays)} insert(s), "
        f"{len(plan.parts)} sound part(s), {len(graph.inputs)} input(s){integrity}"
    )


def _text_note(plan: RenderPlan, args: argparse.Namespace) -> str:
    """Says how many text cues the film will not show; a graphics file is trusted to lay them."""
    if args.graphics is not None or not plan.undrawn_text:
        return ""
    return (
        f"note: {plan.undrawn_text} text cue(s) of the manifest are not drawn: ffkit shows a "
        "title cue only as the card of a shot without a picture; lay the others with "
        "--graphics FILE (references/side-files.md)\n"
    )


def _run_plan(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    prepared = _prepare(args, err)
    _preflight_report(args, err)
    plan, graph, manifest, places = (
        prepared.plan,
        prepared.graph,
        prepared.manifest,
        prepared.places,
    )
    if args.graphics is not None:
        err.write(f"graphics: {len(prepared.graphics)} overlay(s) checked\n")
    if any(item.job for item in prepared.graphics):
        err.write("graphics: HTML pages are checked, then added to the graph during render\n")
    if manifest is not None:
        for finding in check_logo_sizes(manifest.logo_cues, plan.width, plan.height):
            err.write(f"{finding.level.value}: {finding.message}\n")
    if manifest is not None and manifest.captions:
        moved = "" if places is None else f", {places.count} place(s) from {args.caption_places}"
        err.write(
            f"captions: the render burns in {len(manifest.captions)} caption cue(s) of the "
            f"manifest{moved}\n"
        )
    err.write(_summary(plan, graph) + "\n" + _lengths(plan) + "\n" + _text_note(plan, args))
    out.write(graph.script)
    return EXIT_OK


CAPABILITY_TIMEOUT_S = 30.0


def _capabilities(kind: str) -> set[str]:
    try:
        listing = run_tool(["ffmpeg", "-hide_banner", f"-{kind}"], CAPABILITY_TIMEOUT_S).stdout_text
    except ToolError as error:
        raise PreflightError(
            f"ffmpeg_{kind}",
            f"cannot list this FFmpeg's {kind}: {error}",
            "Install FFmpeg with ffprobe and put both on PATH.",
        ) from error
    return {
        fields[1]
        for line in listing.splitlines()
        if len(fields := line.split()) > 2
        and all(char == "." or char.isupper() for char in fields[0])
    }


def _need_filters(plan: RenderPlan, extra: set[str] | None = None) -> None:
    """Check configured effects, HDR conversion and optional filters needed by the job."""
    used, hdr = plan.effects_used, plan.hdr_sources
    available = _capabilities("filters")
    missing = missing_filters(used, available)
    if missing:
        raise PreflightError(
            "ffmpeg_filters",
            f"this ffmpeg lacks the filter(s) the effects need: {', '.join(missing)}",
            "Install FFmpeg with these filters or change the selected effects.",
        )
    lacking = sorted({"zscale", "tonemap"} - available)
    if hdr and lacking:
        raise PreflightError(
            "ffmpeg_filters",
            f"{', '.join(path.name for path in hdr)} is HLG or PQ video, which needs the "
            f"filter(s) {', '.join(lacking)} to become SDR, and this ffmpeg lacks them",
            "Use FFmpeg built with libzimg, or convert the input to SDR first.",
        )
    missing = sorted((extra or set()) - available)
    if missing:
        raise PreflightError(
            "ffmpeg_filters",
            f"this ffmpeg lacks required filters: {', '.join(missing)}",
            "Install FFmpeg with these filters or change the render inputs.",
        )


def _run_effects(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    for effect in Catalogue.load():
        out.write(effect_row(effect) + "\n")
    return EXIT_OK


def _bound_manifest(args: argparse.Namespace) -> Manifest | None:
    """The bound manifest, or None for a reel edit, which holds no cue and no series."""
    return None if is_reel_file(args.manifest) else load_manifest(args.manifest)


def _caption_places(args: argparse.Namespace, manifest: Manifest | None) -> CaptionPlaces | None:
    if args.caption_places is None:
        return None
    if manifest is None:
        raise PlacesError(f"{args.caption_places}: a reel edit has no manifest captions to place")
    return load_places(args.caption_places, manifest)


def _graphic_entries(args: argparse.Namespace, manifest: Manifest | None) -> list[dict[str, Any]]:
    # An ad's manifest draws its end cards without a graphics file.
    entries = [] if manifest is None else ad_entries(manifest)
    if args.graphics:
        entries += load_spec(args.graphics)
    return entries


def _render_requirements(
    plan: RenderPlan, manifest: Manifest | None, graphics: Sequence[PreparedGraphic], master: str
) -> None:
    needs_pages = any(item.job is not None for item in graphics)
    filters = {"blackdetect", "freezedetect", "ebur128"}
    if graphics or plan.overlays:
        filters.add("overlay")
    if plan.captions or plan.titles or (manifest is not None and manifest.captions):
        filters.add("ass")
    if any(piece.lines for piece in plan.pieces):
        filters.add("drawtext")
    pieces = (*plan.pieces, *(insert.piece for insert in plan.overlays))
    if any(piece.grade and piece.grade.cubes for piece in pieces):
        filters.add("lut3d")
    _need_filters(plan, filters)

    encoders = {"libx264", "aac"}
    if master != "none":
        encoders.update(("pcm_s24le", "dnxhd" if master == "dnxhr_lb" else "prores_ks"))
    if needs_pages:
        encoders.add("prores_ks")
    missing = sorted(encoders - _capabilities("encoders"))
    if missing:
        raise PreflightError(
            "ffmpeg_encoders",
            f"this ffmpeg lacks required encoders: {', '.join(missing)}",
            "Install FFmpeg with these encoders or change the output format.",
        )
    needs_vp9 = any(item.overlay.path.suffix == ".webm" and item.job is None for item in graphics)
    if needs_vp9 and "libvpx-vp9" not in _capabilities("decoders"):
        raise PreflightError(
            "ffmpeg_decoders",
            "this ffmpeg lacks libvpx-vp9 for WebM overlays",
            "Install FFmpeg with libvpx or use a MOV overlay.",
        )
    if needs_pages:
        try:
            find_chrome()
            gl_mode()
        except GraphicsError as error:
            raise PreflightError(
                "graphics_browser", str(error), "Check FFKIT_CHROME and FFKIT_GL."
            ) from error


def _prepare(args: argparse.Namespace, err: TextIO) -> PreparedRender:
    if shutil.which("ffprobe") is None:
        raise PreflightError(
            "ffprobe_unavailable", "ffprobe is not on PATH", "Install FFmpeg with ffprobe."
        )
    try:
        manifest = _bound_manifest(args)
        plan = _plan(args, manifest)
        places = _caption_places(args, manifest)
    except UnusableVoice as error:
        raise PreflightError(
            "voice_unusable", str(error), "Bind a usable voice file or correct the stem timing."
        ) from error
    except FfkitError as error:
        raise PreflightError(
            "invalid_plan",
            str(error),
            "Correct the manifest or side file and run ffkit plan again.",
        ) from error

    folder = getattr(args, "out", Path("."))
    try:
        if manifest is not None:
            folder = series_folder(folder, manifest.project.series_id)
    except ValueError as error:
        raise PreflightError("output_folder", str(error), "Use a plain series id.") from error
    cache = getattr(args, "graphics_cache", None) or folder / CACHE_FOLDER
    refresh_arg = getattr(args, "refresh_graphics", None)
    refresh = (
        None
        if refresh_arg is None
        else frozenset(shot.strip() for shot in refresh_arg.split(",") if shot.strip())
    )
    composer = GraphicsComposer(
        plan, cache, ComposerTools(progress=lambda line: err.write(line + "\n")), refresh
    )
    try:
        entries = _graphic_entries(args, manifest)
        graphics = composer.prepare(entries)
    except GraphicsError as error:
        raise PreflightError(
            "graphics_input",
            str(error),
            "Correct the named graphics entry and run ffkit plan again.",
        ) from error

    if plan.width % 2 or plan.height % 2:
        raise PreflightError(
            "output_size",
            f"H.264 needs even dimensions, got {plan.width}x{plan.height}",
            "Set even width and height in the manifest.",
        )
    if args.master == "dnxhr_lb" and (plan.width < 256 or plan.height < 120):
        raise PreflightError(
            "output_size",
            "DNxHR LB needs a picture of at least 256x120",
            "Use --master prores or --master none for a smaller picture.",
        )
    _render_requirements(plan, manifest, graphics, args.master)
    graph = compile_plan(plan, tuple(item.overlay for item in graphics if item.job is None))
    return PreparedRender(plan, manifest, entries, places, composer, graphics, graph)


def _preflight_report(
    args: argparse.Namespace, err: TextIO, error: PreflightError | None = None
) -> None:
    if not getattr(args, "preflight_json", False):
        return
    findings = (
        []
        if error is None
        else [{"code": error.code, "message": str(error), "next": error.next_action}]
    )
    err.write("preflight-json: " + json.dumps({"ok": error is None, "findings": findings}) + "\n")


@contextmanager
def _pass(err: TextIO, name: str) -> Iterator[None]:
    """Says on stderr that a long pass has started and how long it took, so a render of half an
    hour shows signs of life."""
    err.write(f"{name} ...\n")
    err.flush()
    began = time.monotonic()
    yield
    err.write(f"{name}: done in {time.monotonic() - began:.1f} s\n")
    err.flush()


def _run_render(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    authored = RenderInputs.capture(args, (), {}, missing_ok=True)
    prepared = _prepare(args, err)
    plan, manifest, entries, places = (
        prepared.plan,
        prepared.manifest,
        prepared.entries,
        prepared.places,
    )
    folder = args.out if manifest is None else series_folder(args.out, manifest.project.series_id)
    try:
        outputs = choose_outputs(
            folder, args.name or args.manifest.stem, args.master, args.review_crf
        )
    except ValueError as error:
        raise PreflightError(
            "output_options", str(error), "Correct the requested output name or CRF."
        ) from error
    if args.timeout is not None and (not math.isfinite(args.timeout) or args.timeout <= 0):
        raise PreflightError(
            "output_options",
            f"--timeout must be positive and finite, got {args.timeout}",
            "Specify a positive timeout in seconds or omit --timeout.",
        )
    _preflight_report(args, err)
    if manifest is not None and manifest.captions:
        cache = args.graphics_cache or folder / CACHE_FOLDER
        captions = burned_captions(manifest, plan, cache, places)
        plan = replace(plan, captions=captions)
        err.write(f"captions: {len(manifest.captions)} caption cue(s) of the manifest burned in\n")
    overlays: tuple[GraphicOverlay, ...] = ()
    if entries:
        cache = args.graphics_cache or folder / CACHE_FOLDER
        composer = prepared.composer
        with _pass(err, f"graphics: laying {len(entries)} overlay(s)"):
            overlays = composer.render_overlays(prepared.graphics)
        err.write(
            f"graphics: {composer.rendered} rendered, {composer.reused} reused from {cache}"
            + (
                f", {composer.reused_despite_changes} reused despite changes (--refresh-graphics)"
                if args.refresh_graphics is not None
                else ""
            )
            + "\n"
        )
    total_frames = plan.length

    def progress(frame: int) -> None:
        err.write(f"encode: frame {frame}/{total_frames}\n")
        err.flush()

    renderer = Renderer(timeout_s=args.timeout, progress=progress)
    plan = renderer.level_stems(plan)
    if plan.loudnorm is not None:
        with _pass(err, "loudness: measuring pass"):
            fit = renderer.measure_loudness(plan, compile_plan(plan, overlays))
        err.write(
            f"measured: gain {fit.gain_db:+.2f} dB, limiter at {fit.ceiling_db:.2f} dBFS, "
            f"expected {fit.lufs:.1f} LUFS and {fit.peak:.1f} dBTP in the review file\n"
        )
        plan = replace(plan, loudnorm=replace(plan.loudnorm, fit=fit))
    graph = compile_plan(plan, overlays)
    sources = {Path(item.path) for item in graph.inputs}
    sources.update(path for item in prepared.graphics for path in item.dependencies)
    # Reel captions are supplied as inputs. The title track and manifest captions come from JSON.
    if manifest is None and plan.captions is not None:
        sources.add(plan.captions.file)
    pieces = (*plan.pieces, *(overlay.piece for overlay in plan.overlays))
    sources.update(cube for piece in pieces if piece.grade for cube in piece.grade.cubes)
    inputs = RenderInputs.capture(args, sources, authored.check() | dict(plan.input_digests))
    err.write(_summary(plan, graph) + "\n" + _text_note(plan, args))
    with _pass(err, f"render: {plan.seconds:.1f} s of film, {len(plan.pieces)} piece(s)"):
        renderer.render(plan, graph, outputs)
    if outputs.master is not None:
        out.write(f"master: {outputs.master}\n")
    out.write(f"review: {outputs.review}\ngraph: {outputs.graph}\n")
    prober = FfprobeProber()
    verifier = Verifier(prober)
    cards = tuple(card_windows(plan, entries, overlays=overlays, prober=prober))
    checks = checks_for(
        plan, verifier, cards, source=args.manifest, manifest=manifest, places=places
    )
    findings: dict[Path, list[Finding]] = {}
    coverage: dict[Path, dict[str, str]] = {}
    for path in (each for each in (outputs.master, outputs.review) if each is not None):
        with _pass(err, f"verify: {path.name}"):
            result = checks.check(path)
        out.write(f"\n{path.name}\n{report_text(result.findings)}")
        findings[path] = result.findings
        coverage[path] = {
            **result.coverage,
            "graphics_dependencies": (
                "some custom pages did not declare dependencies"
                if any(not item.cacheable for item in prepared.graphics)
                else "known files recorded"
            ),
        }
    RenderReceipt(inputs, cards, findings, coverage).write(outputs.receipt)
    out.write(f"receipt: {outputs.receipt}\n")
    verify = shlex.join(
        [
            "ffkit",
            "verify",
            str(args.manifest),
            str(outputs.review),
            "--receipt",
            str(outputs.receipt),
        ]
    )
    out.write(
        f"\nnext: watch {outputs.review}; `{verify}` repeats the check; "
        "`pubkit listing` (publish) writes the upload text\n"
    )
    return EXIT_FAILED if any(has_errors(report) for report in findings.values()) else EXIT_OK


def _run_graphics(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if args.graphics_command == "still":
        return pagepreview.run_still(args, out)
    if args.graphics_command == "keepout":
        return keepout.run_keepout(args, out)
    try:
        params = json.loads(args.params.read_text(encoding="utf-8")) if args.params else {}
    except (OSError, json.JSONDecodeError) as error:
        raise GraphicsError(f"{args.params} cannot be read as JSON: {error}") from error
    name = template_name(args.page)
    if name is not None:
        made = resolve_template(name, params)
        job = PageJob(made.page, args.size, args.fps, args.duration, made.params, made.mounts)
    else:
        job = PageJob(Path(args.page), args.size, args.fps, args.duration, params)
    done = GraphicsRenderer().render(job, args.out)
    out.write(f"{done.path}: {done.frames} frames, {done.seconds:.2f} s\n")
    return EXIT_OK


def _run_verify(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    replay = RenderReceipt.read(args.receipt) if args.receipt is not None else None
    known_digests = None
    if replay is not None:
        replay.restore(args)
        known_digests = replay.inputs.check()
    manifest = _bound_manifest(args)
    plan = _plan(args, manifest, known_digests=known_digests)
    cards = replay.cards if replay else card_windows(plan, _graphic_entries(args, manifest))
    checks = checks_for(
        plan,
        Verifier(FfprobeProber()),
        cards,
        source=args.manifest,
        manifest=manifest,
        places=_caption_places(args, manifest),
    )
    result = checks.check(args.file, args.target_lufs)
    out.write(
        report_json(result.findings, coverage=result.coverage)
        if args.json
        else report_text(result.findings)
    )
    return EXIT_FAILED if has_errors(result.findings) else EXIT_OK


def _run_match(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if not 0.0 <= args.strength <= 1.0:
        raise PlanError(f"--strength must lie in 0..1, got {args.strength}")
    manifest = load_manifest(args.manifest)
    plan = Planner(FfprobeProber(), None, args.font).plan(manifest)
    look = None
    if args.look:
        look = Path(args.look)
        if args.look in LOOKS:
            look = args.out / "looks" / f"{args.look}.cube"
            write_cube(look, get_look(args.look).cube())
        elif not look.is_file():
            raise PlanError(f"--look is neither a look name nor a file: {args.look}")
    matcher = ShotMatcher(FrameSampler(), args.strength)
    report = matcher.match(plan, manifest, args.out, hero=args.hero, look=look)
    out.write(match_text(report))
    out.write(
        f"grades: {args.out / 'grades.json'}\nnext: ffkit render MANIFEST --grades that file\n"
    )
    return EXIT_OK


def _run_look(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if args.look_command == "list":
        for spec in LOOKS.values():
            suggestion = f" [texture: {spec.texture}]" if spec.texture else ""
            out.write(f"{spec.name}: {spec.summary}{suggestion}\n")
        return EXIT_OK
    spec = get_look(args.name)
    write_cube(args.out, spec.cube(args.size))
    out.write(f"{args.out}\n")
    return EXIT_OK


def _keywords(listed: str | None, path: Path | None) -> tuple[str, ...]:
    found = [k.strip() for k in (listed or "").split(",")]
    if path is not None:
        try:
            found += [k.strip() for k in path.read_text(encoding="utf-8-sig").splitlines()]
        except OSError as error:
            raise ScanError(f"cannot read the keywords file {path}: {error}") from error
    return tuple(dict.fromkeys(k for k in found if k))


def _run_fonts(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if args.fonts_command == "list":
        roster = load_roster()
        for role, faces in sorted(roster.by_role().items()):
            out.write(f"{role}\n")
            for face in faces:
                out.write(f"  {face.fontname} (weight {face.weight}, Bold 0)\n")
        return EXIT_OK
    try:
        text = args.ass.read_text(encoding="utf-8-sig")
    except OSError as error:
        raise FontError(f"cannot read {args.ass}: {error!r}") from error
    problems = FontFolder(args.fontsdir).check(text)
    if args.render and not problems:
        # The same hidden user fonts as `render`, or a variable font of a shipped family wins.
        with tempfile.TemporaryDirectory(prefix="ffkit-home-") as home:
            guard = FontGuard(env=isolated_env(Path(home)))
            problems = guard.problems(args.ass, args.fontsdir, last_event_end_s(text))
    for problem in problems:
        err.write(f"{PROG}: {problem}\n")
    if not problems:
        out.write("every font resolves\n")
    return EXIT_FAILED if problems else EXIT_OK


def _run_scan(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    # Imported here: only this command needs numpy, and a missing one stops only this command.
    try:
        from ffkit.scan import Scanner, ScanOptions, summary_text
    except ModuleNotFoundError as error:
        if error.name != "numpy":
            raise
        raise ScanError(
            f"scan needs numpy, which {sys.executable} lacks: {sys.executable} -m pip install numpy"
        ) from error
    try:
        options = ScanOptions(
            step_s=args.step,
            cut_threshold=args.cut_threshold,
            min_shot_s=args.min_shot,
            silence_db=args.silence_db,
            top=args.top,
            timeout_s=args.timeout,
            transcript=args.transcript,
            mode=args.mode,
            language=args.language,
            keywords=_keywords(args.keywords, args.keywords_file),
        )
    except ValueError as error:
        raise ScanError(str(error)) from error
    result = Scanner(FfprobeProber()).scan(args.video, args.out, options)
    out.write(summary_text(result))
    return EXIT_OK


def _run_reframe(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    settings = FitSettings(parse_aspect(args.aspect), args.max_zoom)
    if args.out.exists():
        raise FfkitError(f"{args.out} exists; ffkit never overwrites a file")
    cuts = read_scan_cuts(args.scan) if args.scan else None
    reframer = Reframer(settings, args.subject, args.fps, args.box)
    document, stats = reframer.analyse(args.video, args.start, args.end, cuts)
    write_new(args.out, document)
    err.write(
        f"{stats.samples} samples in {stats.seconds:.1f} s ({stats.per_second:.1f} per second), "
        f"{stats.shots} shot(s), {stats.faces} face(s), {stats.bodies} person box(es)"
        + ("" if stats.yunet else ", YuNet weights missing")
        + "\n"
    )
    out.write(f"crop path: {args.out}\n")
    return EXIT_OK


def _run_reframe_film(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    settings = FitSettings(parse_aspect(args.aspect), 1.0)

    def analyse(
        video: Path, start: float, end: float | None, boxes: Sequence[Box]
    ) -> dict[str, object]:
        document, _ = Reframer(settings, "auto", args.fps, boxes).analyse(video, start, end)
        return document

    report = FilmReframer(analyse, args.box).run(load_manifest(args.manifest), args.out)
    for warning in report.warnings:
        err.write(f"{PROG}: {warning}\n")
    out.write(f"{len(report.paths)} crop paths; render with --reframe {args.out / MAP_NAME}\n")
    return EXIT_OK


def _run_beats(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from ffkit import beats as beating  # numpy

    tracker = beating.choose_tracker(args.tracker)
    if args.tracker == "auto" and tracker == "numpy":
        err.write(
            f"{PROG}: Beat This! cannot run ({beating.beat_this_gap()}); using the numpy "
            "tracker, which is less exact (see the README)\n"
        )
    if not args.song.is_file():
        raise beating.BeatsError(f"song not found: {args.song}")
    found = beating.analyse(beating.decode(args.song), args.meter, tracker=tracker)
    beating.write_analysis(args.song, found, args.out)
    err.write(
        f"{PROG}: {found.tool['name']} found {len(found.beats_s)} beats at {found.bpm:.1f} bpm, "
        f"{len(found.downbeats_s)} downbeats, {len(found.hits_s)} hits\n"
    )
    out.write(f"{args.out}\n")
    return EXIT_OK


def _run_doctor(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    return doctor_cli.run_weights(args, out)


def _run_beatfit(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from ffkit import beatfit_run  # numpy

    for line in beatfit_run.run_beatfit(args, FfprobeProber()):
        err.write(line + "\n")
    out.write(f"{args.out}\n")
    return EXIT_OK


def _run_captions(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    status, lines = captionrun.run_captions(args)
    for line in lines:
        out.write(line + "\n")
    return status


def _run_transitions(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if args.out is not None:
        suggesting.check_new(args.out)
    song = load_song_grid(args.beats) if args.beats else None
    settings = suggesting.Settings(
        lightness_jump=args.lightness_jump,
        colour_jump=args.colour_jump,
        zoom_ratio=args.zoom_ratio,
        whip_flow=args.whip_flow,
        seconds_per_transition=args.seconds_per_transition,
    )
    stated: dict[str, str] = {}
    if is_reel_file(args.edit):
        edit = load_reel(args.edit)
        plan = ReelPlanner(FfprobeProber(), with_captions=False).plan(edit)
        stated = {
            shot.shot_id: shot.effect.effect.effect_id
            for shot in edit.shots
            if shot.effect is not None and shot.effect.effect.kind == "transition"
        }
    else:
        # The side files of a render (grades, effects, reframes) do not change what is measured.
        plan = Planner(FfprobeProber()).plan(load_manifest(args.edit))
    document = suggesting.suggest(plan, args.edit, settings, song=song, stated=stated)
    if args.out is not None:
        write_new(args.out, document)
        err.write(f"{PROG}: proposals written to {args.out}\n")
    out.write(suggesting.describe(document) + "\n")
    return EXIT_OK


COMMANDS = {
    "captions": _run_captions,
    "transitions": _run_transitions,
    "cuts": cuts_cli.run,
    "doctor": _run_doctor,
    "scan": _run_scan,
    "reframe": _run_reframe,
    "reframe-film": _run_reframe_film,
    "beats": _run_beats,
    "beatfit": _run_beatfit,
    "music": music_cli.run,
    "viewing": viewing_cli.run,
    "plan": _run_plan,
    "render": _run_render,
    "verify": _run_verify,
    "effects": _run_effects,
    "match": _run_match,
    "look": _run_look,
    "graphics": _run_graphics,
    "fonts": _run_fonts,
}


def run(argv: Sequence[str], out: TextIO, err: TextIO) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as stop:
        return int(stop.code) if isinstance(stop.code, int) else EXIT_USAGE
    level = (logging.WARNING, logging.INFO, logging.DEBUG)[min(args.verbose, 2)]
    logging.basicConfig(
        level=level, stream=err, format=f"{PROG}: %(levelname)s %(message)s", force=True
    )
    try:
        return COMMANDS[args.command](args, out, err)
    except PreflightError as error:
        err.write(f"{PROG}: {error.code}: {error}\nnext: {error.next_action}\n")
        _preflight_report(args, err, error)
        return EXIT_FAILED
    except FfkitError as error:
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED


def main(
    argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    return run(sys.argv[1:] if argv is None else argv, out or sys.stdout, err or sys.stderr)
