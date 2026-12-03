"""The animkit command line: parses, dispatches, and turns expected errors into one message."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol, TextIO

from animkit.cut_sheets import CutSpec, SheetCutter
from animkit.depth import DepthError, DepthEstimator, save_depth
from animkit.doctor import MODELS, Doctor
from animkit.errors import AnimError
from animkit.graphics import frame_count
from animkit.importer import ImportOptions, SvgImporter
from animkit.inbetween import SPACINGS, Inbetweener, InbetweenRequest
from animkit.judge import EVERY_S, JudgeRecorder, JudgeSheetMaker, SheetBrief, claims_of
from animkit.migrate import FileMigration
from animkit.panel import MAX_PLANES, MAX_PLATES, PanelSplitter, SplitRequest
from animkit.render import SceneRenderer, StageRenderer
from animkit.review_page_io import ReviewFolder
from animkit.rhubarb import LipsyncRequest, Rhubarb
from animkit.rig import RigChecker
from animkit.scene import SceneReader
from animkit.stage_camera import CameraEstimator, from_intrinsics
from animkit.stage_cards import CardMaker, CardOptions
from animkit.stage_compare import StageComparer
from animkit.stage_judge import StageJudgeRecorder, StageSheetMaker
from animkit.stage_model import INTENTS, StageReader
from animkit.stage_probe import StageProbe
from animkit.stage_round import RoundBrief, StageRounds, orientations
from animkit.stage_scale import scale_stage_file
from animkit.take_receipt import render_with_receipt
from animkit.takes import TakeRecord, TakesExporter
from animkit.takes_manifest import (
    ManifestWriter,
    Series,
    StemRecord,
    read_stems,
)
from animkit.takes_page import TakesPage
from animkit.visibility import STEP_S, VisibilityMeter, drawn_parts
from animkit.weights import WeightsError

LOG = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
MANIFEST = Path(__file__).resolve().parents[2] / ".claude-plugin" / "plugin.json"

Handler = Callable[[argparse.Namespace, TextIO], int]


def plugin_version(manifest: Path = MANIFEST) -> str:
    try:
        version = json.loads(manifest.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError) as error:
        raise AnimError(f"the plugin manifest {manifest} cannot be read: {error}") from error
    if not isinstance(version, str) or not version:
        raise AnimError(f"the plugin manifest {manifest} gives no version")
    return version


def run_doctor(args: argparse.Namespace, out: TextIO, doctor: Doctor | None = None) -> int:
    doctor = doctor or Doctor()
    if args.fetch is not None:
        try:
            folder = doctor.fetch(args.fetch)
        except WeightsError as error:
            raise AnimError(str(error)) from error
        out.write(f"{args.fetch}: present in {folder}\n")
        return EXIT_OK
    findings = doctor.findings()
    for finding in findings:
        out.write(finding.line() + "\n")
    missing = [finding.name for finding in findings if finding.required and finding.found is None]
    if missing:
        LOG.warning("required tools missing: %s", ", ".join(missing))
    return EXIT_FAILED if missing else EXIT_OK


def run_depth(args: argparse.Namespace, out: TextIO) -> int:
    estimator = DepthEstimator.from_cache()
    save_depth(estimator.estimate_file(args.image), args.out)
    out.write(f"{args.out}: 16-bit depth of {args.image.name}, white the nearest\n")
    return EXIT_OK


def run_panel_split(args: argparse.Namespace, out: TextIO) -> int:
    estimator = None
    if not args.flat:
        try:
            estimator = DepthEstimator.from_cache()
        except DepthError as error:
            # Difference mattes still peel the layers; the user hears why depth is missing.
            LOG.warning("no depth: %s", error)
            out.write(f"no depth, so layers from differences only and a flat background: {error}\n")
    request = SplitRequest(args.panel, tuple(args.plate), args.out, args.planes, args.duration)
    for layer in PanelSplitter(estimator).split(request):
        out.write(f"{layer.file}: depth {layer.depth:g}, {100 * layer.share:.1f}% of the frame\n")
    out.write(f"{args.out / 'scene.json'}: the scene, far to near, with a push in\n")
    return EXIT_OK


def run_scene_check(args: argparse.Namespace, out: TextIO) -> int:
    scene = SceneReader().read(args.scene)
    width, height = scene.size
    frames = frame_count(scene.duration_s, scene.fps)
    out.write(
        f"{args.scene}: {width}x{height} at {scene.fps} fps, {scene.duration_s:g} s, "
        f"{frames} frame(s), {len(scene.parts)} part(s), {len(scene.tracks)} track(s); "
        f"renders as {scene.encoding}\n"
    )
    return EXIT_OK


def run_migrate(args: argparse.Namespace, out: TextIO) -> int:
    migration = FileMigration(args.file, args.dry_run)
    done = migration.run()
    for note in done.notes:
        out.write(f"{note}\n")
    if args.dry_run:
        out.write(f"{args.file}: {len(done.notes)} change(s); dry run, nothing written\n")
    else:
        out.write(f"{args.file}: rewritten to version 2; version 1 kept as {migration.kept}\n")
    return EXIT_OK


def run_stage_check(args: argparse.Namespace, out: TextIO) -> int:
    stage = StageReader().read(args.stage)
    width, height = stage.size
    camera = stage.camera
    frames = frame_count(stage.duration_s, stage.fps)
    out.write(
        f"{args.stage}: {width}x{height} at {stage.fps} fps, {stage.duration_s:g} s, "
        f"{frames} frame(s), look {stage.look}; "
        f"{stage.count('mesh')} mesh(es), {stage.count('card')} card(s), "
        f"{stage.count('box', 'cylinder', 'sphere')} primitive(s), {len(stage.lights)} light(s); "
        f"{camera.intent} camera at {camera.fov_y:g} degrees with {len(camera.keys)} key(s); "
        f"renders as {stage.encoding}\n"
    )
    return EXIT_OK


def run_stage_render(args: argparse.Namespace, out: TextIO) -> int:
    start = time.monotonic()
    done = render_with_receipt(args.stage, args.out, StageReader().parse, StageRenderer().render)
    took = time.monotonic() - start
    out.write(
        f"{done.path}: {done.frames} frames, {done.seconds:g} s, WebGL on {done.gl}; "
        f"drawn in {took:.1f} s at {done.frames / took:.1f} fps\n"
    )
    return EXIT_OK


def run_stage_compare(args: argparse.Namespace, out: TextIO) -> int:
    result = StageComparer().run(args.reference, args.scene, args.at, args.out)
    if args.json:
        out.write(json.dumps(result.as_json(), indent=2) + "\n")
    else:
        out.write(f"{args.out}: {result.summary()}\n")
    return EXIT_OK


def run_stage_judge_sheet(args: argparse.Namespace, out: TextIO) -> int:
    path = StageSheetMaker().make(args.reference, args.a, args.b, args.at, args.out)
    out.write(f"{path}\n")
    return EXIT_OK


def run_stage_judge_record(args: argparse.Namespace, out: TextIO) -> int:
    answer = sys.stdin.read() if str(args.answer) == "-" else _read(args.answer)
    verdict = StageJudgeRecorder().record(args.sheet, answer)
    out.write("\n".join(verdict.lines()) + "\n")
    return EXIT_OK


def run_stage_round_prepare(args: argparse.Namespace, out: TextIO) -> int:
    brief = RoundBrief(args.reference, args.candidate, args.incumbent, args.at)
    out.write(f"{StageRounds().prepare(brief, args.out)}\n")
    return EXIT_OK


def run_stage_round_resume(args: argparse.Namespace, out: TextIO) -> int:
    out.write(f"{StageRounds().resume(args.round)}\n")
    return EXIT_OK


def run_stage_round_record(args: argparse.Namespace, out: TextIO) -> int:
    answer = sys.stdin.read() if str(args.answer) == "-" else _read(args.answer)
    verdict, best = StageRounds().record(args.round, answer)
    out.write("\n".join([*verdict.lines(), f"best: {best}"]) + "\n")
    return EXIT_OK


def run_stage_orientations(args: argparse.Namespace, out: TextIO) -> int:
    out.write(f"{orientations(args.stage, args.prop, args.at, args.out)}\n")
    return EXIT_OK


def run_stage_probe(args: argparse.Namespace, out: TextIO) -> int:
    report = StageProbe().probe(
        StageReader().read(args.stage), args.at, every_frame=args.every_frame
    )
    if args.json:
        out.write(json.dumps(report.as_json(), indent=2) + "\n")
    else:
        for finding in report.findings:
            out.write(finding.line() + "\n")
        moments = ", ".join(f"{t:g}" for t in report.moments)
        out.write(
            f"{args.stage}: {report.faults} fault(s), {report.warnings} warning(s) at {moments} s"
            f"; visibility {report.visibility_coverage}, card crossings {report.card_coverage}\n"
        )
    return EXIT_FAILED if report.faults else EXIT_OK


def run_stage_cards(args: argparse.Namespace, out: TextIO) -> int:
    options = CardOptions(
        take=args.take,
        out=args.out,
        feet=(args.feet[0], args.feet[1]),
        scale=args.scale,
        edge=args.edge,
        centre_feet=args.centre_feet,
        mirror=args.mirror,
    )
    made = CardMaker().make(options)
    feet = ", ".join(f"{value:g}" for value in made.feet)
    out.write(
        f"wrote {args.out}: {made.count} frame(s) of {made.width}x{made.height}, feet at ({feet})\n"
    )
    return EXIT_OK


def run_stage_scale(args: argparse.Namespace, out: TextIO) -> int:
    scaler = scale_stage_file(args.stage, args.by, args.out)
    floored = f"; held at their floor: {', '.join(scaler.floored)}" if scaler.floored else ""
    out.write(f"wrote {args.out}: {args.stage} scaled by {args.by:g}{floored}\n")
    return EXIT_OK


def run_stage_camera(
    args: argparse.Namespace, out: TextIO, estimator: CameraEstimator | None = None
) -> int:
    if args.intrinsics is not None:
        estimate = from_intrinsics(args.intrinsics)
    else:
        estimate = (estimator or CameraEstimator.from_cache()).estimate_file(args.reference)
    out.write(json.dumps(estimate.report(args.intent), indent=2) + "\n")
    return EXIT_OK


def run_scene_visibility(
    args: argparse.Namespace, out: TextIO, meter: VisibilityMeter | None = None
) -> int:
    scene = SceneReader().read(args.scene)
    parts = args.part or drawn_parts(scene)
    meter = meter or VisibilityMeter()
    findings = []
    for part in parts:
        measured = meter.measure(scene, part, args.step)
        out.write(measured.summary() + "\n")
        findings += measured.findings()
    for finding in findings:
        out.write(finding + "\n")
    if not findings:
        out.write(f"{args.scene}: every part measured shows when it acts\n")
    return EXIT_FAILED if findings else EXIT_OK


def run_judge_sheet(
    args: argparse.Namespace, out: TextIO, maker: JudgeSheetMaker | None = None
) -> int:
    if args.at is not None and not args.package:
        raise AnimError("--at needs --package: the overlays added in post are read from it")
    if args.at is not None and args.at < 0:
        raise AnimError(f"--at is a second of the film, 0 or more, got {args.at:g}")
    claims = claims_of(args.package) if args.package else ()
    if args.claims:
        claims += _lines(args.claims)
    facts = _lines(args.facts) if args.facts else ()
    notes: tuple[str, ...] = ()
    scene = args.scene
    if (
        scene is not None
        and args.take.is_file()
        and scene.stat().st_mtime > args.take.stat().st_mtime
    ):
        notes = (
            f"{scene.name} changed after {args.take.name} was rendered: the zooms follow "
            "the scene as it is now and may miss what the take shows",
        )
        out.write(f"note: {notes[0]}\n")
    brief = SheetBrief(args.every, args.script, claims, facts, notes, args.at, args.package)
    read = None if scene is None else SceneReader().read(scene)
    sheet = (maker or JudgeSheetMaker()).make(args.take, read, args.out, brief)
    out.write(f"{sheet}\n")
    return EXIT_OK


def run_judge_record(args: argparse.Namespace, out: TextIO) -> int:
    answer = sys.stdin.read() if str(args.answer) == "-" else _read(args.answer)
    verdict = JudgeRecorder().record(args.sheet, answer)
    out.write("\n".join(verdict.lines()) + "\n")
    return EXIT_FAILED if verdict.blocking() else EXIT_OK


def _lines(path: Path) -> tuple[str, ...]:
    return tuple(line.strip() for line in _read(path).splitlines() if line.strip())


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        raise AnimError(f"{path} cannot be read: {error}") from error


def run_render(args: argparse.Namespace, out: TextIO) -> int:
    done = render_with_receipt(args.scene, args.out, SceneReader().parse, SceneRenderer().render)
    out.write(f"{done.path}: {done.frames} frames, {done.seconds:g} s\n")
    return EXIT_OK


def run_lipsync(args: argparse.Namespace, out: TextIO, rhubarb: Rhubarb | None = None) -> int:
    scene = SceneReader().read(args.scene)
    mouth = next((part for part in scene.parts if part.id == args.part), None)
    if mouth is None:
        raise AnimError(f"{args.scene} has no part {args.part}")
    request = LipsyncRequest(args.audio, mouth, args.text, args.phonetic, args.at)
    action = (rhubarb or Rhubarb()).action(request)
    out.write(json.dumps(action, indent=2) + "\n")
    return EXIT_OK


def run_cut(args: argparse.Namespace, out: TextIO) -> int:
    spec = CutSpec.read(args.spec)
    counts = SheetCutter().cut(spec, args.out)
    parts = ", ".join(f"{ident} {count} px" for ident, count in counts.items())
    out.write(f"wrote {args.out}: {len(counts)} sheet(s) in paint order: {parts}\n")
    return EXIT_OK


def run_import(args: argparse.Namespace, out: TextIO) -> int:
    if args.out.exists():
        raise AnimError(f"{args.out} exists; import writes a new scene and never overwrites one")
    mirrors = tuple(_pairs(args.mirror, "--mirror", "TARGET=SOURCE").items())
    rests = tuple(_rests(_pairs(args.rest, "--rest", "PART=DEGREES")).items())
    options = ImportOptions(args.fps, args.duration, args.background, mirrors, rests)
    parents = _pairs(args.parent, "--parent", "CHILD=PARENT")
    importer = _importer(args.source, parents, args.key, args.palette)
    scene = importer.scene(args.source, options)
    checked = SceneReader().parse(scene)
    args.out.write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
    roots = [part.id for part in checked.parts if part.parent is None]
    out.write(
        f"{args.out}: {len(checked.parts)} part(s) from {args.source}, top level "
        f"{', '.join(roots)}; to move a pivot, set `at` to the same point, then "
        "`animkit rig check`\n"
    )
    return EXIT_OK


class _Importer(Protocol):
    def scene(self, source: Path, options: ImportOptions) -> dict[str, object]: ...


def _rests(pairs: dict[str, str]) -> dict[str, float]:
    rests = {}
    for part, text in pairs.items():
        try:
            rests[part] = float(text)
        except ValueError:
            raise AnimError(f"--rest {part}={text}: the turn is degrees, a number") from None
    return rests


def _pairs(pairs: list[str] | None, flag: str, shape: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for pair in pairs or []:
        left, _, right = pair.partition("=")
        if not left.strip() or not right.strip():
            raise AnimError(f"{flag} takes {shape}, got {pair!r}")
        found[left.strip()] = right.strip()
    return found


def _importer(
    source: Path, parents: dict[str, str], key: str | None, palette: str | None
) -> _Importer:
    kind = "png" if source.is_dir() else source.suffix.lower().lstrip(".")
    if parents and kind != "png":
        raise AnimError(f"{source}: --parent is for PNG parts; SVG and PSD groups nest instead")
    if key is not None and kind != "png":
        raise AnimError(f"{source}: --key is for PNG part sheets; SVG and PSD layers keep alpha")
    if palette is not None and kind != "png":
        raise AnimError(
            f"{source}: --palette is for PNG part sheets; SVG and PSD art keeps its fills"
        )
    if kind == "svg":
        return SvgImporter()
    if kind not in ("psd", "png"):
        raise AnimError(f"{source}: import reads .svg, .psd, .png or a folder of .png files")
    try:
        from animkit import raster
    except ModuleNotFoundError as error:
        raise AnimError(
            f"{kind.upper()} import needs {error.name}: python3 -m pip install "
            "psd-tools==1.26.1 vtracer==0.6.15 (see animkit doctor)"
        ) from error
    if kind == "psd":
        return raster.PsdImporter()
    return raster.PngImporter(
        parents,
        None if key is None else raster.ChromaKey.parse(key),
        None if palette is None else raster.Palette.parse(palette),
    )


def run_rig_check(args: argparse.Namespace, out: TextIO) -> int:
    palette = [c.strip() for c in args.palette.split(",") if c.strip()] if args.palette else []
    findings = RigChecker(palette).findings(SceneReader().read(args.scene))
    for finding in findings:
        out.write(finding.line() + "\n")
    if not findings:
        out.write(f"{args.scene}: the rig has no findings\n")
    return EXIT_FAILED if findings else EXIT_OK


def run_takes_export(
    args: argparse.Namespace, out: TextIO, exporter: TakesExporter | None = None
) -> int:
    if args.out.exists():
        raise AnimError(
            f"{args.out} exists; takes export writes a new file and never overwrites one"
        )
    takes = [TakeRecord(shot, Path(scene), Path(take)) for shot, scene, take in args.take]
    document = (exporter or TakesExporter()).document(takes, args.ledger_id)
    args.out.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    out.write(f"{args.out}: {len(takes)} take(s) as ledger {args.ledger_id}, provider animation\n")
    if args.film is not None:
        folder = ReviewFolder.of_film(args.film.resolve())
        page = TakesPage(folder, f"animkit {plugin_version()}").write(
            takes, str(document["created_at"])
        )
        out.write(f"{page}: the animation section shows {len(takes)} take(s)\n")
    return EXIT_OK


def run_takes_manifest(
    args: argparse.Namespace, out: TextIO, writer: ManifestWriter | None = None
) -> int:
    if args.out.exists():
        raise AnimError(
            f"{args.out} exists; takes manifest writes a new file and never overwrites one"
        )
    takes = [TakeRecord(shot, Path(scene), Path(take)) for shot, scene, take in args.take]
    stems = [_stem(values) for values in args.stem or []]
    if args.stems is not None:
        stems += read_stems(args.stems)
    if (args.series is None) != (args.episode is None):
        raise AnimError("--series and --episode go together")
    series = None if args.series is None else Series(args.series, args.episode)
    manifest_writer = writer or ManifestWriter(report=lambda message: out.write(message + "\n"))
    document = manifest_writer.document(takes, stems, args.manifest_id, series)
    args.out.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    shots: list[dict[str, float]] = document["shots"]  # type: ignore[assignment]
    seconds = sum(shot["planned_s"] for shot in shots)
    out.write(
        f"{args.out}: {len(takes)} take(s) and {len(stems)} stem(s), {seconds:g} s; render it "
        f"with `ffkit render {args.out} --out DIR` (ffmpeg-render)\n"
    )
    return EXIT_OK


def _stem(values: list[str]) -> StemRecord:
    if len(values) not in (2, 3):
        raise AnimError(f"--stem takes KIND FILE and an optional start in s, got {values}")
    try:
        at = float(values[2]) if len(values) == 3 else 0.0
    except ValueError:
        raise AnimError(f"--stem: the start is seconds, got {values[2]!r}") from None
    return StemRecord(values[0], Path(values[1]), at)


def run_inbetween(args: argparse.Namespace, out: TextIO) -> int:
    scene = SceneReader().read(args.scene)
    part = next((part for part in scene.parts if part.id == args.part), None)
    if part is None:
        raise AnimError(f"{args.scene} has no part {args.part}")
    for name in (args.first, args.last):
        if name not in part.swaps:
            raise AnimError(f"part {part.id} has no drawing {name}")
    names = [f"{args.first}_{args.last}_{k}" for k in range(1, args.count + 1)]
    taken = sorted(set(names) & set(part.swaps))
    if taken:
        raise AnimError(f"part {part.id} already has a drawing {', '.join(taken)}")
    request = InbetweenRequest(
        part.swaps[args.first], part.swaps[args.last], args.count, args.spacing
    )
    drawn = Inbetweener().drawings(request)
    out.write(json.dumps(dict(zip(names, drawn, strict=True)), indent=2) + "\n")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="animkit", description="Tools of the animation plugin.")
    parser.add_argument("--version", action="store_true", help="print the version and stop")
    parser.add_argument("-v", "--verbose", action="store_true", help="log decisions to stderr")
    commands = parser.add_subparsers(dest="command")
    doctor = commands.add_parser(
        "doctor",
        help="say which programs and packages are found",
        description="Lists each program, package and model animkit uses, where it was found, and "
        "the install line of each missing one. --fetch NAME fetches one pinned model into the "
        "weights cache shared with the other plugins, kept only when its size and SHA-256 match. "
        "Exit status: 0 when Chrome and ffmpeg are found, 1 when either is missing or a fetch "
        "fails.",
    )
    doctor.add_argument("--fetch", metavar="NAME", help=f"fetch this model ({', '.join(MODELS)})")
    doctor.set_defaults(handler=run_doctor)
    depth = commands.add_parser(
        "depth",
        help="write the depth map of a picture",
        description="Estimates the relative depth of a picture with Depth Anything V2 Small on "
        "onnxruntime and writes it as a 16-bit grey PNG at the picture's size, white the nearest. "
        "Relative only: no distances. Needs onnxruntime and the model, fetched once with "
        "`animkit doctor --fetch depth-anything-v2-small`. Never overwrites a file.",
    )
    depth.add_argument("image", type=Path, help="the picture (PNG, JPEG or WebP)")
    depth.add_argument("--out", type=Path, required=True, help="the new .png to write")
    depth.set_defaults(handler=run_depth)
    panel = commands.add_parser("panel", help="turn flat panels into layered scenes")
    panel_commands = panel.add_subparsers(dest="panel_command", required=True)
    split = panel_commands.add_parser(
        "split",
        help="peel a panel into layers from its clean plates",
        description="Each --plate is the panel with one more object edited out, nearest first; "
        "each layer is where a picture differs from the next, widened by depth to the near "
        "pixels beside it, and the last plate fills the holes behind them. The background is "
        "cut into --planes bands by its own depth. Writes layers/*.png and a scene.json with a "
        "slow push in into a new folder. Without onnxruntime or the model, or with --flat, the "
        "mattes are differences only and the background one flat plane.",
    )
    split.add_argument(
        "panel", type=Path, help="the panel (PNG, JPEG or WebP), cropped inside its border"
    )
    split.add_argument(
        "--plate", type=Path, action="append", required=True,
        help=f"a clean plate, nearest object removed first; 1 to {MAX_PLATES}",
    )  # fmt: skip
    split.add_argument("--out", type=Path, required=True, help="a new or empty folder")
    split.add_argument(
        "--planes", type=int, default=2, help=f"bands of the background, 1 to {MAX_PLANES}"
    )
    split.add_argument("--duration", type=float, default=4.0, help="seconds of the push in")
    split.add_argument("--flat", action="store_true", help="skip depth even when it is there")
    split.set_defaults(handler=run_panel_split)
    scene = commands.add_parser("scene", help="check scene files")
    scene_commands = scene.add_subparsers(dest="scene_command", required=True)
    check = scene_commands.add_parser(
        "check",
        help="check one scene file and say how it renders",
        description="Reads a scene file and refuses it with the field and value at fault. An "
        "opaque scene (one with a background) renders as H.264 .mp4; one without keeps its "
        "alpha and renders as ProRes 4444 .mov.",
    )
    check.add_argument("scene", type=Path, help="the scene JSON")
    check.set_defaults(handler=run_scene_check)
    visibility = scene_commands.add_parser(
        "visibility",
        help="measure how much of each part shows, step by step",
        description="Renders each part as a mask, alone and in the scene, and prints the share "
        "of its own drawing that shows. Lists a part that moves while under 30% visible, one "
        "that flickers (two or more glimpses shorter than 0.3 s) and one that never shows. "
        "Exit status 1 when anything is listed. Each part is one render, so name the parts "
        "that act with --part on a long scene.",
    )
    visibility.add_argument("scene", type=Path, help="the scene JSON")
    visibility.add_argument(
        "--part", action="append", help="a part to measure; repeat it (default: every drawn part)"
    )
    visibility.add_argument(
        "--step", type=float, default=STEP_S, help="seconds between samples (1/12)"
    )
    visibility.set_defaults(handler=run_scene_visibility)
    migrate = commands.add_parser(
        "migrate",
        help="rewrite a version 1 scene or stage file to version 2",
        description="Rewrites a version 1 scene or stage in place, with the same poses frame for "
        "frame. A scene part's at becomes its position, and its keys hold the value itself. A "
        "stage object becomes a child of what it rests on, with position and rotate; only what "
        "rests on a turning support moves differently, and the notes name it. The version 1 "
        "text is kept beside it as FILE.v1.json.",
    )
    migrate.add_argument("file", type=Path, help="the scene or stage JSON")
    migrate.add_argument("--dry-run", action="store_true", help="list the changes, write nothing")
    migrate.set_defaults(handler=run_migrate)
    stage = commands.add_parser("stage", help="check and build 3D stage takes")
    stage_commands = stage.add_subparsers(dest="stage_command", required=True)
    stage_check = stage_commands.add_parser(
        "check",
        help="check one stage file and say how it renders",
        description="Reads a stage file (objects in metres placed by relations, a camera with "
        "its intent, light, environment and look) and refuses it with the field and value at "
        "fault. GLBs, card PNGs and an HDRI are read from beside the stage file.",
    )
    stage_check.add_argument("stage", type=Path, help="the stage JSON")
    stage_check.set_defaults(handler=run_stage_check)
    stage_camera = stage_commands.add_parser(
        "camera",
        help="estimate the camera that drew a reference frame",
        description="Prints a camera block for a stage file (lens, height, pitch as position "
        "and target, roll) and the estimate behind it, from MoGe-2 run locally. With "
        "--intrinsics, the lens comes from fal moge-3's answer instead and the rest is left "
        "level. Pin the camera first: every likeness check needs a matched camera.",
    )
    stage_camera.add_argument("reference", type=Path, help="the reference frame")
    stage_camera.add_argument("--intent", choices=INTENTS, default="medium", help="shot intent")
    stage_camera.add_argument(
        "--intrinsics", type=Path, help="fal moge-3's answer JSON, used instead of MoGe-2"
    )
    stage_camera.set_defaults(handler=run_stage_camera)
    stage_compare = stage_commands.add_parser(
        "compare",
        help="compare a stage frame with its reference on one sheet",
        description="Writes a new PNG sheet (reference, scene, onion skin, edges) and prints "
        "where the two part: SSIM per region of a 3x3 grid, the palette distance in CIEDE2000, "
        "edge density and tone. SCENE is a stage JSON drawn at --at, or a picture. The reference "
        "is centre-cropped to the scene's aspect.",
    )
    stage_compare.add_argument("reference", type=Path, help="the reference frame")
    stage_compare.add_argument("scene", type=Path, help="the stage JSON, or a rendered frame")
    stage_compare.add_argument("--at", type=float, default=0.0, help="seconds into the stage")
    stage_compare.add_argument("--out", type=Path, required=True, help="the new sheet PNG")
    stage_compare.add_argument("--json", action="store_true", help="print the metrics as JSON")
    stage_compare.set_defaults(handler=run_stage_compare)
    stage_judge = stage_commands.add_parser(
        "judge", help="judge two stage frames against a reference with the stage-judge"
    )
    stage_judge_commands = stage_judge.add_subparsers(dest="stage_judge_command", required=True)
    stage_sheet = stage_judge_commands.add_parser(
        "sheet",
        help="write the two plates and questions of one A/B judgement",
        description="Writes a new folder with plate-1.png (reference, a, b) and plate-2.png "
        "(reference, b, a), sheet.json and sheet.md with the questions S1 to S6 that the "
        "stage-judge agent answers. A and B are stage JSONs drawn at --at, or pictures.",
    )
    stage_sheet.add_argument("reference", type=Path, help="the reference frame")
    stage_sheet.add_argument("--a", type=Path, required=True, help="the first candidate")
    stage_sheet.add_argument("--b", type=Path, required=True, help="the second candidate")
    stage_sheet.add_argument("--at", type=float, default=0.0, help="seconds into the stages")
    stage_sheet.add_argument("--out", type=Path, required=True, help="the new sheet folder")
    stage_sheet.set_defaults(handler=run_stage_judge_sheet)
    stage_record = stage_judge_commands.add_parser(
        "record",
        help="check the stage-judge's answer and write verdict.json",
        description="Checks the answer against the sheet: every question of both plates picked "
        "left, right or same, each with a reason. Maps the sides back to a and b; a question "
        "whose pick follows the side is a tie. Prints the winner and each question, or refuses "
        "the answer and names every fault.",
    )
    stage_record.add_argument("sheet", type=Path, help="the sheet folder")
    stage_record.add_argument(
        "--answer", type=Path, required=True, help="the answer JSON, or - for stdin"
    )
    stage_record.set_defaults(handler=run_stage_judge_record)
    stage_round = stage_commands.add_parser("round", help="checkpoint a stage comparison and judge")
    round_commands = stage_round.add_subparsers(dest="round_command", required=True)
    prepare = round_commands.add_parser("prepare", help="start a round and write its judge sheet")
    prepare.add_argument("reference", type=Path, help="the reference frame")
    prepare.add_argument("--candidate", type=Path, required=True, help="the revised stage JSON")
    prepare.add_argument(
        "--incumbent", type=Path, required=True, help="the current best stage JSON"
    )
    prepare.add_argument("--at", type=float, default=0.0, help="seconds into both stages")
    prepare.add_argument("--out", type=Path, required=True, help="the new round folder")
    prepare.set_defaults(handler=run_stage_round_prepare)
    resume = round_commands.add_parser("resume", help="finish a round using its saved stills")
    resume.add_argument("round", type=Path, help="the existing round folder")
    resume.set_defaults(handler=run_stage_round_resume)
    record = round_commands.add_parser("record", help="save the verdict and pick the best stage")
    record.add_argument("round", type=Path, help="the existing round folder")
    record.add_argument(
        "--answer", type=Path, required=True, help="judge answer JSON, or - for stdin"
    )
    record.set_defaults(handler=run_stage_round_record)
    turn = stage_commands.add_parser("orientations", help="draw one prop at four quarter turns")
    turn.add_argument("stage", type=Path, help="the stage JSON")
    turn.add_argument("prop", help="the object id to turn")
    turn.add_argument("--at", type=float, default=0.0, help="seconds into the stage")
    turn.add_argument("--out", type=Path, required=True, help="the new sheet PNG")
    turn.set_defaults(handler=run_stage_orientations)
    stage_probe = stage_commands.add_parser(
        "probe",
        help="find what a viewer would see wrong in a stage, before a render",
        description="Opens the stage in headless Chrome and checks visibility, camera placement, "
        "card crossings, layout and exposure at sampled moments. A missing object is a warning "
        "unless visibility was checked on every frame. Exits 1 on any fault.",
    )
    stage_probe.add_argument("stage", type=Path, help="the stage JSON")
    stage_probe.add_argument(
        "--at",
        type=float,
        action="append",
        help="a moment in seconds (default: first, middle, last and frames near keys)",
    )
    stage_probe.add_argument(
        "--every-frame",
        action="store_true",
        help="check card crossings on every frame; visibility still uses sampled moments",
    )
    stage_probe.add_argument("--json", action="store_true", help="print the report as JSON")
    stage_probe.set_defaults(handler=run_stage_probe)
    stage_cards = stage_commands.add_parser(
        "cards",
        help="turn an alpha take into the frames of a stage card",
        description="Writes a new folder of PNG frames (f001.png on) and meta.json (frames, w, h, "
        "feet) from a take with alpha: scaled, cropped to what any frame draws. --feet is the "
        "point the figure stands on, in the take's pixels; --centre-feet crops evenly about it, "
        "so the card's middle column is the feet, and --mirror then flips the card about it. "
        "--edge adds a paper ring that many pixels wide round the figure, as a cut-out has.",
    )
    stage_cards.add_argument("take", type=Path, help="the take, with alpha")
    stage_cards.add_argument("--out", type=Path, required=True, help="the new folder")
    stage_cards.add_argument(
        "--feet", type=float, nargs=2, required=True, metavar=("X", "Y"), help="the feet point"
    )
    stage_cards.add_argument("--scale", type=float, default=0.25, help="size factor (0.25)")
    stage_cards.add_argument("--edge", type=int, default=0, help="paper edge in pixels (0, none)")
    stage_cards.add_argument(
        "--centre-feet", action="store_true", help="crop evenly about the feet"
    )
    stage_cards.add_argument(
        "--mirror", action="store_true", help="flip left to right about the feet"
    )
    stage_cards.set_defaults(handler=run_stage_cards)
    stage_scale = stage_commands.add_parser(
        "scale",
        help="scale a stage to tabletop size for miniature focus",
        description="Writes a new stage with every length of a version 2 stage multiplied by "
        "--by: positions, x/y/z keys, heights and sizes, the camera and its keys, focus "
        "distances, lights and the ground, with point and spot lights dimmed by its square as "
        "they fall off with distance. Angles, times, the lens and the frame stay, so the "
        "picture is the same and depth of field blurs it like a model set. A length below what "
        "a stage takes is held at that floor and named. The new file goes beside the old, since "
        "its GLBs and cards are read from there.",
    )
    stage_scale.add_argument("stage", type=Path, help="the life-size stage JSON")
    stage_scale.add_argument("--by", type=float, required=True, help="the factor, e.g. 0.2")
    stage_scale.add_argument("--out", type=Path, required=True, help="the new stage JSON")
    stage_scale.set_defaults(handler=run_stage_scale)
    stage_render = stage_commands.add_parser(
        "render",
        help="render one stage file to a new take",
        description="Renders every frame of a stage in headless Chrome with three.js and encodes "
        "the take. The output must not exist; it ends in .mp4 for a stage with a background, "
        ".mov for one with alpha. $FFKIT_GL picks the GL: auto, gpu or software.",
    )
    stage_render.add_argument("stage", type=Path, help="the stage JSON")
    stage_render.add_argument("--out", type=Path, required=True, help="the new take file")
    stage_render.set_defaults(handler=run_stage_render)
    judge = commands.add_parser("judge", help="judge a rendered take with the anim-judge")
    judge_commands = judge.add_subparsers(dest="judge_command", required=True)
    sheet = judge_commands.add_parser(
        "sheet",
        help="write the frames, zooms and questions of one take",
        description="Writes OUT/frames (unique frames near --every seconds, the first and last "
        "frame, frames around scene keys, and a grid of zooms: each "
        "top-level part, and hands and shoulders at 3x, placed from the scene's masks), "
        "sheet.json and sheet.md with the questions Q1 to Q8 that the anim-judge agent answers. "
        "The claim list comes from --package and --claims; --facts adds design facts and rulings. "
        "With --at and --package the overlays laid on in post that overlap the take are listed, "
        "since they are in no take.",
    )
    sheet.add_argument("take", type=Path, help="the rendered take")
    sheet.add_argument(
        "--scene", type=Path, help="the scene JSON of the take; without it, frames and no zooms"
    )
    sheet.add_argument("--out", type=Path, required=True, help="a new folder for the sheet")
    sheet.add_argument("--script", type=Path, help="the script or beats of this take")
    sheet.add_argument("--package", type=Path, help="a production package to read claims from")
    sheet.add_argument("--claims", type=Path, help="a text file of claim lines, one a line")
    sheet.add_argument(
        "--facts", type=Path, help="a text file of design facts and rulings, one a line"
    )
    sheet.add_argument(
        "--at",
        type=float,
        help="the second of the film where this take starts; needs --package, lists its overlays",
    )
    sheet.add_argument(
        "--every", type=float, default=EVERY_S, help="seconds between regular samples (0.5)"
    )
    sheet.set_defaults(handler=run_judge_sheet)
    record = judge_commands.add_parser(
        "record",
        help="check the judge's answer and write verdict.json",
        description="Checks the answer against the sheet: every question answered pass, fail or "
        "unverified, each finding with a question, a second of the take, a frame or zoom the "
        "sheet lists and a severity. Prints the findings, worst first. Exit status 1 when a "
        "blocker or a major is found, or when the answer is refused, which names every fault.",
    )
    record.add_argument("sheet", type=Path, help="the sheet folder")
    record.add_argument(
        "--answer", type=Path, required=True, help="the answer JSON, or - for stdin"
    )
    record.set_defaults(handler=run_judge_record)
    render = commands.add_parser(
        "render",
        help="render one scene to a new take",
        description="Renders every frame of a scene in headless Chrome and encodes the take. "
        "The output must not exist; it ends in .mp4 for an opaque scene, .mov for one with alpha.",
    )
    render.add_argument("scene", type=Path, help="the scene JSON")
    render.add_argument("--out", type=Path, required=True, help="the new take file")
    render.set_defaults(handler=run_render)
    lipsync = commands.add_parser(
        "lipsync",
        help="time a mouth part to a voice line",
        description="Runs Rhubarb Lip Sync on the voice line and prints a lipsync action for the "
        "scene's actions list. The mouth part's swaps are named A to F, plus G, H and X where "
        "drawn; Rhubarb uses only the shapes the part has. English is recognised from speech; "
        "for other languages pass --phonetic (quality UNTESTED).",
    )
    lipsync.add_argument("audio", type=Path, help="the voice line, any format ffmpeg reads")
    lipsync.add_argument("--scene", type=Path, required=True, help="the scene JSON")
    lipsync.add_argument("--part", required=True, help="the mouth part of the scene")
    lipsync.add_argument("--text", type=Path, help="a text file of the spoken words")
    lipsync.add_argument("--at", type=float, default=0.0, help="when the line starts, in s")
    lipsync.add_argument("--phonetic", action="store_true", help="recognise sounds, not words")
    lipsync.set_defaults(handler=run_lipsync)
    importer = commands.add_parser(
        "import",
        help="make a scene of parts from layered art",
        description="Reads an SVG, a PSD, a PNG or a folder of PNG files on one page. In SVG "
        "each group with an id or Inkscape label is a part; in PSD each group, and each layer at "
        "the top. Nested groups are child parts, a group or folder named NAME_swaps holds the "
        "drawings of part NAME, and a layer or shape named pivot sets the pivot (in SVG also "
        'data-pivot="x,y"). Without one, a child pivots where its pixels overlap its parent, '
        "else on its centre. PSD and PNG are traced to flat-colour paths with vtracer. "
        "Writes a new scene with no tracks.",
    )
    importer.add_argument("source", type=Path, help="the layered art, or a folder of PNG files")
    importer.add_argument("--out", type=Path, required=True, help="the new scene JSON")
    importer.add_argument("--fps", type=int, default=24, help="frames per second (24)")
    importer.add_argument("--duration", type=float, default=4.0, help="seconds (4)")
    importer.add_argument("--background", help="a colour; without one the take keeps alpha")
    importer.add_argument(
        "--parent",
        action="append",
        metavar="CHILD=PARENT",
        help="hang one PNG part on another; repeat for each joint",
    )
    importer.add_argument(
        "--key", metavar="COLOUR", help="clear this flat background colour from PNG part sheets"
    )
    importer.add_argument(
        "--palette",
        metavar="COLOURS",
        help="snap PNG part colours to these, comma separated, e.g. #2d3142,#fff",
    )
    importer.add_argument(
        "--mirror",
        action="append",
        metavar="TARGET=SOURCE",
        help="draw part TARGET as SOURCE flipped about its parent's middle, e.g. leg_l=leg_r",
    )
    importer.add_argument(
        "--rest",
        action="append",
        metavar="PART=DEGREES",
        help="turn a part to its rest pose, e.g. arm_l=-60 to lower a sheet's A-pose arm; "
        "rig check names the value",
    )
    importer.set_defaults(handler=run_import)
    cut = commands.add_parser(
        "cut",
        help="cut a flat ink master on green into part sheets for import --key",
        description="Writes a new folder of same-size sheets, NN_part.png in paint order, each "
        "holding one part on #00ff00, from a JSON spec: master, root, parts (id, seeds on the "
        "part's flat fills, and optional pivot, cap_r, add_box, split with pivot_fore), "
        "paint_order, and optional cuts, overlap_px (6), ink_luma (110) and pad_x (0).",
    )
    cut.add_argument("spec", type=Path, help="the cut spec, JSON; master is relative to it")
    cut.add_argument("--out", type=Path, required=True, help="the new folder of sheets")
    cut.set_defaults(handler=run_cut)
    rig = commands.add_parser("rig", help="check a cutout rig")
    rig_commands = rig.add_subparsers(dest="rig_command", required=True)
    rig_check = rig_commands.add_parser(
        "check",
        help="check pivots, joints, mouth and eye sets, and colours",
        description="Reads a scene and lists each pivot off its part's art, each child hung off "
        "its parent's art, each mouth set without A to F, each open eye without a closed one, "
        "and, with --palette, each colour outside it. Exit status 1 when anything is listed.",
    )
    rig_check.add_argument("scene", type=Path, help="the scene JSON")
    rig_check.add_argument(
        "--palette", help="the allowed colours, comma separated, e.g. #2d3142,#fff"
    )
    rig_check.set_defaults(handler=run_rig_check)
    takes = commands.add_parser("takes", help="hand rendered takes to the edit")
    takes_commands = takes.add_subparsers(dest="takes_command", required=True)
    export = takes_commands.add_parser(
        "export",
        help="write the takes as a generation-ledger export",
        description="Checks each take against its scene (size, frame rate, frame count) and "
        "writes a generation-ledger export with provider animation, state verified and no "
        "cost, for dvr-manifest bind and dramakit takes. Repeat --take; a shot named twice "
        "gets attempts 1, 2 and so on in the order given.",
    )
    export.add_argument(
        "--take",
        nargs=3,
        action="append",
        required=True,
        metavar=("SHOT_ID", "SCENE", "TAKE"),
        help="the shot, the scene or stage JSON and the take rendered from it",
    )
    export.add_argument("--ledger-id", required=True, help="the id of this export")
    export.add_argument("--out", type=Path, required=True, help="the new export JSON")
    export.add_argument(
        "--film", type=Path, help="also write the animation section of this film's review page"
    )
    export.set_defaults(handler=run_takes_export)
    manifest = takes_commands.add_parser(
        "manifest",
        help="write a film of takes alone as a bound assembly manifest",
        description="For a film made only of animkit takes, with no production package: checks "
        "each take against its scene and writes a bound assembly manifest that ffkit render "
        "reads as is. The takes play in the order given, cut together and silent; each --stem "
        "is a sound file (voice, music, sfx or ambience) laid from its start in seconds, 0 when "
        "left out. All takes share one frame size and rate.",
    )
    manifest.add_argument(
        "--take",
        nargs=3,
        action="append",
        required=True,
        metavar=("SHOT_ID", "SCENE", "TAKE"),
        help="the shot, the scene or stage JSON and the take rendered from it, in play order; "
        "a folder for TAKE picks its newest SHOT_ID...-vN or _tN take",
    )
    manifest.add_argument(
        "--stem", nargs="+", action="append", metavar="KIND FILE [AT_S]", help="a sound stem"
    )
    manifest.add_argument(
        "--stems",
        type=Path,
        help="a JSON list of stems (kind, file, at_s, gain_db, duck_priority), files read from "
        "its folder",
    )
    manifest.add_argument("--series", help="the series id; ffkit files the episode under it")
    manifest.add_argument("--episode", type=int, help="the episode number, from 1")
    manifest.add_argument("--manifest-id", required=True, help="the id of this manifest")
    manifest.add_argument("--out", type=Path, required=True, help="the new manifest JSON")
    manifest.set_defaults(handler=run_takes_manifest)
    inbetween = commands.add_parser(
        "inbetween",
        help="draw the in-betweens of two drawings of a part",
        description="Interpolates two swap drawings of a part that share their elements and "
        "attributes, numbers and hex colours only, and prints the new drawings as JSON to add to "
        "the part's swaps. They are a first pass: correct arcs and overlaps by hand.",
    )
    inbetween.add_argument("scene", type=Path, help="the scene JSON")
    inbetween.add_argument("--part", required=True, help="the part whose drawings these are")
    inbetween.add_argument("--from", dest="first", required=True, help="the first key drawing")
    inbetween.add_argument("--to", dest="last", required=True, help="the last key drawing")
    inbetween.add_argument("--count", type=int, default=1, help="how many in-betweens, 1 to 24")
    inbetween.add_argument(
        "--spacing", choices=tuple(SPACINGS), default="even", help="the timing chart's spacing"
    )
    inbetween.set_defaults(handler=run_inbetween)
    return parser


def main(
    argv: Sequence[str] | None = None, out: TextIO = sys.stdout, err: TextIO = sys.stderr
) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.ERROR,
        format="%(levelname)s %(name)s: %(message)s",
        stream=err,
        force=True,
    )
    try:
        if args.version:
            out.write(f"animkit {plugin_version()}\n")
            return EXIT_OK
        handler: Handler | None = getattr(args, "handler", None)
        if handler is None:
            parser.print_usage(err)
            return EXIT_USAGE
        return handler(args, out)
    except AnimError as error:
        err.write(f"animkit: {error}\n")
        return EXIT_FAILED
