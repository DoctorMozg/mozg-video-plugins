"""`animkit judge sheet` and `judge record`: the frames, zooms and fixed questions the anim-judge
answers about one rendered take, and the check of its answer."""

from __future__ import annotations

import json
import logging
import math
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby
from pathlib import Path
from typing import TypedDict, cast

from animkit.errors import AnimError
from animkit.frame_samples import event_frames
from animkit.masks import Box, MaskFrame, MaskRender, Pane
from animkit.mediarun import ToolError, run_tool
from animkit.rig import ARM
from animkit.scene_model import Part, Scene
from animkit.take_receipt import sha256
from animkit.takes import Probe, ffprobe

LOG = logging.getLogger(__name__)

EVERY_S = 0.5
TILE = 400
COLUMNS = 4
ZOOM = 3
# A part whose box covers more of the frame than this is the set, which the full frame shows.
SET_SHARE = 0.5
# Many more frames than this crowd one judge's reading; a long take is judged shot by shot.
MANY_FRAMES = 60
FRAME_TIMEOUT_S = 60.0
SIDE = r"(?:l|r|left|right)"
HAND = re.compile(rf"^(?:\w+_)?(?:hand_{SIDE}|{SIDE}_hand)$")
# A forearm drawn with its hand, which a rig made from a sheet often has.
FOREARM = re.compile(
    rf"^(?:\w+_)?(?:(?:fore(?:arm)?|lower_?arm)_{SIDE}|{SIDE}_(?:fore|lower_?)arm)$"
)
# An opening tag of anything but a group: art made of `<g/>` alone draws nothing.
DRAWING = re.compile(r"<(?!/|g[\s/>])")
SEVERITIES = ("blocker", "major", "minor")
RESULTS = ("pass", "fail", "unverified")


class Question(TypedDict):
    id: str
    name: str
    ask: str


QUESTIONS: tuple[Question, ...] = (
    {
        "id": "Q1",
        "name": "support",
        "ask": "Everything rests on something: feet on the floor, a "
        "held thing in a hand, a thing on a desk; nothing floats or sinks into a surface.",
    },
    {
        "id": "Q2",
        "name": "anatomy",
        "ask": "Every body has its parts once, joined where they "
        "belong: no doubled or missing hand, no limb that splits from its joint, no shoulder flap "
        "or sleeve stub sticking out of a torso, nothing that reads as a second hand.",
    },
    {
        "id": "Q3",
        "name": "pose",
        "ask": "Rest poses read as rest: arms hang unless a gesture "
        "lifts them, no A-pose held through a line, a gesture reaches what it aims at.",
    },
    {
        "id": "Q4",
        "name": "occlusion",
        "ask": "What moves is seen while it acts: no part that "
        "acts hidden behind another, flickers through gaps or pops in front and behind.",
    },
    {
        "id": "Q5",
        "name": "text",
        "ask": "Text and overlays are whole and legible, spelled as "
        "meant, inside the frame, and not covering a face or a hand at work.",
    },
    {
        "id": "Q6",
        "name": "script",
        "ask": "Each beat of the script for this take happens on "
        "screen, in its order; unverified when no script is given.",
    },
    {
        "id": "Q7",
        "name": "claims",
        "ask": "What is shown or written keeps to the claim list "
        "below; with no list, any stated fact (a place, a number, a promise, a regulator) is a "
        "minor finding for the owner to check.",
    },
    {
        "id": "Q8",
        "name": "other",
        "ask": "Anything else a viewer would stop at: a prop that "
        "changes between frames, a wrong scale, a part drawn in the wrong layer.",
    },
)


class FrameRow(TypedDict):
    frame: str
    source_frame: int
    t_s: float
    file: str
    zooms: str | None
    tiles: list[str]
    checks: list[str]


class SheetFile(TypedDict):
    sheet: str
    take: str
    duration_s: float
    size: list[int]
    every_s: float
    source_frames: int
    frames: list[FrameRow]
    script: str | None
    claims: list[str]
    facts: list[str]
    film_start_s: float | None
    post: list[str]
    notes: list[str]
    questions: list[str]


@dataclass(frozen=True)
class SheetBrief:
    every_s: float = EVERY_S
    script: Path | None = None
    claims: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    # Where the take starts in the film, and the package whose overlays are laid on in post.
    film_start_s: float | None = None
    package: Path | None = None


@dataclass(frozen=True)
class Zoom:
    """One tile of a frame's zoom grid: a box of the take, scaled up by `zoom`."""

    label: str
    box: tuple[int, int, int, int]
    zoom: int


@dataclass(frozen=True)
class FrameRead:
    """What one frame's masks give: the zoom tiles and the checks of text parts at an edge."""

    zooms: list[Zoom]
    checks: list[str]


@dataclass(frozen=True)
class Target:
    label: str
    panes: tuple[int, ...]
    kind: str


def claims_of(package: Path) -> tuple[str, ...]:
    """The lines a take must keep to, from a production package's brief."""
    try:
        brief = json.loads(package.read_text(encoding="utf-8")).get("brief", {})
    except (OSError, json.JSONDecodeError) as error:
        raise AnimError(f"the package {package} cannot be read: {error}") from error
    lines = [f"claim: {text}" for text in brief.get("claims", [])]
    lines += [f"constraint: {text}" for text in brief.get("constraints", [])]
    lines += [f"legal line, shown word for word: {item['text']}" for item in brief.get("legal", [])]
    if "name" in brief.get("brand", {}):
        lines.append(f"brand, spelled exactly: {brief['brand']['name']}")
    return tuple(lines)


def post_of(package: Path, start_s: float, duration_s: float) -> tuple[str, ...]:
    """The overlays a package lays on in post that overlap the take, in take seconds."""
    try:
        overlays = json.loads(package.read_text(encoding="utf-8")).get("overlays", [])
    except (OSError, json.JSONDecodeError) as error:
        raise AnimError(f"the package {package} cannot be read: {error}") from error
    end_s = start_s + duration_s
    lines = []
    for item in overlays:
        span = item.get("range_s")
        if not isinstance(span, dict) or "start_s" not in span or "end_s" not in span:
            continue
        first, last = max(span["start_s"], start_s), min(span["end_s"], end_s)
        if first >= last:
            continue
        said = " ".join(str(item.get("text", "")).split())
        what = (
            f"{item.get('kind', 'overlay')}: {said}" if said else str(item.get("kind", "overlay"))
        )
        lines.append(f"{first - start_s:.2f}-{last - start_s:.2f} s, {what}")
    return tuple(lines)


def subjects(scene: Scene) -> list[str]:
    """The figures and props of a scene: top-level parts, with a drawing-less holder of several
    parts (a world or camera root) opened into its children."""
    children: dict[str | None, list[str]] = {}
    for part in scene.parts:
        children.setdefault(part.parent, []).append(part.id)
    drawn = {
        part.id
        for part in scene.parts
        if (part.art and DRAWING.search(part.art))
        or part.swaps
        or part.text
        or part.morph
        or part.image
    }
    found: list[str] = []
    open_ = list(children.get(None, []))
    while open_:
        name = open_.pop(0)
        if name not in drawn and len(children.get(name, [])) > 1:
            open_ = children[name] + open_
        else:
            found.append(name)
    return found


def targets_of(scene: Scene) -> tuple[list[Pane], list[Target]]:
    """The mask panes that place each zoom: subjects, hands, and shoulders on arm pivots."""
    panes: list[Pane] = []
    targets: list[Target] = []
    base_r = 2.5 * scene.size[0] / MaskRender.pane_size(scene)[0]
    by_id = {part.id: part for part in scene.parts}
    for subject in subjects(scene):
        targets.append(Target(subject, (len(panes),), "part"))
        panes.append(Pane(subject, solo=True, subtree=True))
    hands = {part.parent for part in scene.parts if HAND.match(part.id)}
    lower = {part.parent for part in scene.parts if HAND.match(part.id) or FOREARM.match(part.id)}
    for part in scene.parts:
        if HAND.match(part.id) or (FOREARM.match(part.id) and part.id not in hands):
            targets.append(Target(f"hand of {part.id} x{ZOOM}", (len(panes),), "hand"))
            panes.append(Pane(part.id, solo=True, subtree=True))
        elif ARM.match(part.id):
            targets.append(
                Target(f"shoulder of {part.id} x{ZOOM}", (len(panes), len(panes) + 1), "shoulder")
            )
            if part.id not in lower:
                # A one-piece arm ends in its hand: its drawn point farthest from the joint.
                targets.append(Target(f"hand end of {part.id} x{ZOOM}", targets[-1].panes, "end"))
            # The dot sits inside the arm's scaled ancestors, so its radius is divided by theirs.
            pivot_r = base_r / _static_scale(part, by_id)
            # The upper arm's own drawing sizes the tile; with the forearm it would hold the face.
            panes += [Pane(part.id, solo=True), Pane(part.id, solo=True, pivot=pivot_r)]
    for part in scene.parts:
        if _carries_text(part):
            targets.append(Target(part.id, (len(panes),), "text"))
            panes.append(Pane(part.id, solo=True))
    return panes, targets


def _carries_text(part: Part) -> bool:
    return (
        part.text is not None
        or "<text" in (part.art or "")
        or any("<text" in art for art in part.swaps.values())
    )


def checks(frame: MaskFrame, targets: Sequence[Target]) -> list[str]:
    """A line for each text part whose box in this frame touches a border of the picture."""
    found = []
    for target in targets:
        box = frame.box(target.panes[0]) if target.kind == "text" else None
        if box is None:
            continue
        edges = [
            name
            for name, touches in (
                ("left", box[0] <= 0),
                ("top", box[1] <= 0),
                ("right", box[2] >= frame.width),
                ("bottom", box[3] >= frame.height),
            )
            if touches
        ]
        if edges:
            found.append(
                f"{target.label}, which carries text, runs past the {' and '.join(edges)} "
                f"{'edges' if len(edges) > 1 else 'edge'}"
            )
    return found


def _static_scale(part: Part, by_id: dict[str, Part]) -> float:
    """The product of the constant `scale` of a part and its ancestors; keys are not read."""
    product, seen = 1.0, set()
    current: Part | None = part
    while current is not None and current.id not in seen:
        seen.add(current.id)
        product *= current.scale
        current = by_id.get(current.parent) if current.parent else None
    return product if product > 0 else 1.0


def zooms(frame: MaskFrame, targets: Sequence[Target], take: tuple[int, int]) -> list[Zoom]:
    """The tiles of one frame, in take pixels; a target not drawn in the frame has none."""
    sx, sy = take[0] / frame.width, take[1] / frame.height
    tiles = []
    for target in targets:
        box = None if target.kind == "text" else frame.box(target.panes[0])
        if box is None:
            continue
        left, top, right, bottom = box[0] * sx, box[1] * sy, box[2] * sx, box[3] * sy
        if target.kind == "part":
            if (right - left) * (bottom - top) > SET_SHARE * take[0] * take[1]:
                continue
            tiles.append(Zoom(target.label, _clamped(left, top, right, bottom, 0.1, take), 1))
        elif target.kind == "hand":
            # The pad keeps what the hand holds in the tile.
            tiles.append(Zoom(target.label, _clamped(left, top, right, bottom, 0.6, take), ZOOM))
        else:
            dot = frame.box(target.panes[1])
            if dot is None:
                continue
            cx, cy = (dot[0] + dot[2]) / 2 * sx, (dot[1] + dot[3]) / 2 * sy
            half = max(24.0, 0.45 * max(right - left, bottom - top))
            if target.kind == "end":
                tip = frame.farthest(target.panes[0], cx / sx, cy / sy)
                if tip is None:
                    continue
                cx, cy = (tip[0] + 0.5) * sx, (tip[1] + 0.5) * sy
                half = max(24.0, 0.3 * max(right - left, bottom - top))
            tiles.append(
                Zoom(
                    target.label,
                    _clamped(cx - half, cy - half, cx + half, cy + half, 0.0, take),
                    ZOOM,
                )
            )
    return tiles


def _clamped(
    left: float, top: float, right: float, bottom: float, pad: float, take: tuple[int, int]
) -> Box:
    px, py = (right - left) * pad, (bottom - top) * pad
    x0, y0 = max(0, int(left - px)), max(0, int(top - py))
    x1, y1 = min(take[0], int(right + px + 1)), min(take[1], int(bottom + py + 1))
    return x0, y0, max(x1, x0 + 2), max(y1, y0 + 2)


def _sample_indices(count: int, rate: Fraction, every_s: float, scene: Scene | None) -> list[int]:
    step = Fraction(str(every_s)) * rate
    if step <= 1:
        return list(range(count))
    indices = {0, count - 1}
    indices.update(math.floor(position * step) for position in range(math.ceil(count / step)))
    if scene is not None:
        times = [float(number / rate) for number in range(count)]
        for track in scene.tracks:
            indices.update(
                event_frames(times, (key.t for key in track.keys), track.stepping or scene.stepping)
            )
    return sorted(indices)


class JudgeSheetMaker:
    def __init__(self, masks: MaskRender | None = None) -> None:
        self._masks = masks or MaskRender()

    def make(self, take: Path, scene: Scene | None, out: Path, brief: SheetBrief) -> Path:
        """Writes the frames, the zoom grids, sheet.json and sheet.md into `out`, a new folder.
        Without a scene, such as for a whole cut, there are frames and no zooms."""
        if out.exists() or out.is_symlink():
            raise AnimError(f"{out} already exists; a sheet goes into a new folder")
        if brief.script is not None and not brief.script.is_file():
            raise AnimError(f"the script {brief.script} is not there")
        if brief.film_start_s is not None and brief.package is None:
            raise AnimError("the film second of a take needs the package that lists its overlays")
        if not math.isfinite(brief.every_s) or brief.every_s <= 0:
            raise AnimError(f"--every must be a positive finite number, got {brief.every_s:g}")
        facts = ffprobe(take)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".animkit-sheet-", dir=out.parent) as scratch:
                staged = Path(scratch) / "sheet"
                sheet = self._make(take, scene, brief, facts, staged / "frames")
                (staged / "sheet.json").write_text(
                    json.dumps(sheet, indent=2) + "\n", encoding="utf-8"
                )
                (staged / "sheet.md").write_text(_markdown(sheet, out), encoding="utf-8")
                if out.exists() or out.is_symlink():
                    raise AnimError(f"{out} appeared while the sheet was being made")
                staged.rename(out)
        except OSError as error:
            raise AnimError(f"the sheet could not be published to {out}: {error}") from error
        return out / "sheet.md"

    def _make(
        self, take: Path, scene: Scene | None, brief: SheetBrief, facts: Probe, frames: Path
    ) -> SheetFile:
        size = (int(str(facts["width"])), int(str(facts["height"])))
        count = int(str(facts["frames"]))
        fps = float(str(facts["fps"]))
        if not math.isfinite(fps) or fps <= 0 or count <= 0:
            raise AnimError(f"{take} reports {count} frames at {fps:g} fps, so none can be timed")
        rate = scene.fps if scene is not None else Fraction(fps).limit_denominator(1_000_000)
        numbers = _sample_indices(count, rate, brief.every_s, scene)
        if len(numbers) > MANY_FRAMES:
            LOG.warning("%d frames; judge a take this long shot by shot", len(numbers))
        frames.mkdir(parents=True)
        times = self._frames(take, frames, numbers)
        reads = [FrameRead([], []) for _ in numbers]
        if scene is not None:
            if abs(size[0] / size[1] - scene.size[0] / scene.size[1]) > 0.01:
                raise AnimError(
                    f"the take is {size[0]}x{size[1]} and the scene {scene.size[0]}x"
                    f"{scene.size[1]}: not the same shape, so not this scene's take"
                )
            scene_times = [float(number / rate) for number in numbers]
            if not all(
                math.isclose(actual, expected, rel_tol=0, abs_tol=1e-6)
                for actual, expected in zip(times, scene_times, strict=True)
            ):
                raise AnimError(f"{take} and the scene use different frame times for the zooms")
            panes, targets = targets_of(scene)
            reads = self._masks.read_frames(
                scene,
                panes,
                scene_times,
                lambda frame: FrameRead(zooms(frame, targets, size), checks(frame, targets)),
            )
        code = f"AJ-{sha256(take)[:10]}"
        rows: list[FrameRow] = []
        for index, (number, t, read) in enumerate(zip(numbers, times, reads, strict=True), start=1):
            frame = frames / f"f{index:03d}.jpg"
            grid = frames / f"z{index:03d}.jpg"
            shown = read.zooms
            if shown:
                self._grid(frame, shown, grid)
            rows.append(
                {
                    "frame": f"F{index}",
                    "source_frame": number,
                    "t_s": t,
                    "file": frame.name,
                    "zooms": grid.name if shown else None,
                    "tiles": [tile.label for tile in shown],
                    "checks": read.checks,
                }
            )
        post = (
            ()
            if brief.film_start_s is None or brief.package is None
            else post_of(brief.package, brief.film_start_s, float(str(facts["duration_s"])))
        )
        sheet: SheetFile = {
            "sheet": code,
            "take": str(take.resolve()),
            "duration_s": float(str(facts["duration_s"])),
            "size": list(size),
            "every_s": brief.every_s,
            "source_frames": count,
            "frames": rows,
            "script": None if brief.script is None else str(brief.script.resolve()),
            "claims": list(brief.claims),
            "facts": list(brief.facts),
            "film_start_s": brief.film_start_s,
            "post": list(post),
            "notes": list(brief.notes),
            "questions": [q["id"] for q in QUESTIONS],
        }
        LOG.info("sheet %s: %d frames of %s", code, len(rows), take)
        return sheet

    @staticmethod
    def _frames(take: Path, folder: Path, numbers: Sequence[int]) -> list[float]:
        chosen = []
        for _, run in groupby(enumerate(numbers), key=lambda pair: pair[1] - pair[0]):
            block = [number for _, number in run]
            first, last = block[0], block[-1]
            chosen.append(f"eq(n\\,{first})" if first == last else f"between(n\\,{first}\\,{last})")
        try:
            reply = run_tool(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-nostats",
                    "-v",
                    "info",
                    "-i",
                    str(take),
                    "-map",
                    "0:v:0",
                    "-vf",
                    f"select={'+'.join(chosen)},showinfo",
                    "-fps_mode",
                    "passthrough",
                    "-q:v",
                    "3",
                    str(folder / "f%03d.jpg"),
                ],
                FRAME_TIMEOUT_S * 10,
            )
        except ToolError as error:
            raise AnimError(f"frames of {take} cannot be read: {error}") from error
        written = len(list(folder.glob("f*.jpg")))
        if written != len(numbers):
            raise AnimError(f"{written} frames of {take} were written, {len(numbers)} were asked")
        time_base = re.search(r"config in time_base: (\d+/\d+)", reply.stderr_text)
        stamps = re.findall(r"\]\s+n:\s*\d+\s+pts:\s*(-?\d+)", reply.stderr_text)
        if time_base is None or len(stamps) != written:
            raise AnimError(f"could not read the timestamps of all {written} frames from {take}")
        tick = Fraction(time_base[1])
        return [float(int(stamp) * tick) for stamp in stamps]

    @staticmethod
    def _grid(frame: Path, tiles: Sequence[Zoom], out: Path) -> None:
        chains = []
        for index, tile in enumerate(tiles):
            x0, y0, x1, y1 = tile.box
            chains.append(
                f"[s{index}]crop={x1 - x0}:{y1 - y0}:{x0}:{y0},"
                f"scale={(x1 - x0) * tile.zoom}:-2:flags=lanczos,"
                f"scale={TILE}:{TILE}:force_original_aspect_ratio=decrease,"
                f"pad={TILE}:{TILE}:(ow-iw)/2:(oh-ih)/2:color=0x808080[t{index}]"
            )
        count = len(tiles)
        split = f"[0]split={count}" + "".join(f"[s{i}]" for i in range(count))
        if count == 1:
            graph = ";".join([split, *chains]) + ";[t0]null[out]"
        else:
            layout = "|".join(
                f"{(i % COLUMNS) * TILE}_{(i // COLUMNS) * TILE}" for i in range(count)
            )
            inputs = "".join(f"[t{i}]" for i in range(count))
            graph = ";".join(
                [
                    split,
                    *chains,
                    f"{inputs}xstack=inputs={count}:layout={layout}:fill=0x808080[out]",
                ]
            )
        try:
            run_tool(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    str(frame),
                    "-filter_complex",
                    graph,
                    "-map",
                    "[out]",
                    "-q:v",
                    "3",
                    str(out),
                ],
                FRAME_TIMEOUT_S,
            )
        except ToolError as error:
            raise AnimError(f"the zoom grid of {frame.name} cannot be made: {error}") from error


def _markdown(sheet: SheetFile, out: Path) -> str:
    lines = [
        f"# Judge sheet {sheet['sheet']}",
        "",
        f"Take: {sheet['take']} ({sheet['duration_s']} s, {sheet['size']}). The sheet shows "
        f"{len(sheet['frames'])} of {sheet['source_frames']} source frames in "
        f"{out.resolve() / 'frames'}. Each F frame is the whole picture; "
        f"its Z grid holds zooms, {COLUMNS} tiles a row, left to right, in the order listed.",
        "",
    ]
    if sheet["film_start_s"] is not None:
        lines += [f"This take starts at {sheet['film_start_s']:g} s of the film.", ""]
    if sheet["notes"]:
        lines += ["## Notes", "", *(f"- {note}" for note in sheet["notes"]), ""]
    lines += ["## Frames", ""]
    for row in sheet["frames"]:
        number = row["frame"][1:]
        tiles = ", ".join(f"Z{number}.{i + 1} {label}" for i, label in enumerate(row["tiles"]))
        zoom = f"; {row['zooms']}: {tiles}" if row["zooms"] else ""
        flagged = "".join(f"; check: {line}" for line in row["checks"])
        lines.append(
            f"- {row['frame']} at {row['t_s']:.3f} s (source frame {row['source_frame']}): "
            f"{row['file']}{zoom}{flagged}"
        )
    script = sheet["script"] or "none given (Q6 is unverified)"
    lines += ["", "## Script", "", f"{script}", "", "## Claim list", ""]
    lines += [f"- {line}" for line in sheet["claims"]] or ["- none given"]
    if sheet["film_start_s"] is not None:
        lines += ["", "## Added in post", ""]
        lines += [f"- {line}" for line in sheet["post"]] or ["- nothing overlaps this take"]
    lines += ["", "## Design facts and rulings", ""]
    lines += [f"- {line}" for line in sheet["facts"]] or ["- none given"]
    lines += ["", "## Questions", ""]
    lines += [f"- {q['id']} {q['name']}: {q['ask']}" for q in QUESTIONS]
    lines += [
        "",
        "## Answer",
        "",
        "One JSON object, nothing around it:",
        "",
        "```",
        json.dumps(
            {
                "sheet": sheet["sheet"],
                "checked": {q["id"]: "pass" for q in QUESTIONS},
                "findings": [
                    {
                        "q": "Q2",
                        "t_s": 1.5,
                        "where": "...",
                        "what": "...",
                        "severity": "major",
                        "frame": "Z4.2",
                    }
                ],
                "summary": "one or two sentences",
            },
            indent=2,
        ),
        "```",
        "",
    ]
    return "\n".join(lines)


@dataclass(frozen=True)
class Verdict:
    sheet: str
    checked: dict[str, str]
    findings: list[dict[str, object]]
    summary: str

    def blocking(self) -> list[dict[str, object]]:
        return [f for f in self.findings if f["severity"] in ("blocker", "major")]

    def lines(self) -> list[str]:
        head = [f"sheet {self.sheet}: " + ", ".join(f"{q} {r}" for q, r in self.checked.items())]
        found = [
            f"{f['severity']} {f['q']} at {float(str(f['t_s'])):.2f} s ({f['frame']}, "
            f"{f['where']}): {f['what']}"
            for f in sorted(self.findings, key=lambda f: SEVERITIES.index(str(f["severity"])))
        ]
        return [*head, *found, self.summary]


class JudgeRecorder:
    def record(self, folder: Path, answer: str) -> Verdict:
        """Checks the judge's answer against its sheet and writes verdict.json beside it."""
        try:
            sheet = cast(SheetFile, json.loads((folder / "sheet.json").read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as error:
            raise AnimError(f"no sheet in {folder}: {error}") from error
        try:
            found = json.loads(answer)
        except json.JSONDecodeError as error:
            raise AnimError(f"the answer is not JSON: {error}") from error
        verdict = self._checked(sheet, found)
        target = folder / "verdict.json"
        target.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
        LOG.info("verdict of %s: %d finding(s)", verdict.sheet, len(verdict.findings))
        return verdict

    @staticmethod
    def _checked(sheet: SheetFile, found: object) -> Verdict:
        if not isinstance(found, dict):
            raise AnimError("the answer must be one JSON object")
        problems = []
        if found.get("sheet") != sheet["sheet"]:
            problems.append(f"sheet is {found.get('sheet')!r}, the sheet is {sheet['sheet']}")
        questions = sheet["questions"]
        checked = found.get("checked")
        if not isinstance(checked, dict):
            checked = {}
            problems.append("checked is missing")
        for q in questions:
            if checked.get(q) not in RESULTS:
                problems.append(
                    f"checked.{q} is {checked.get(q)!r}, not one of {', '.join(RESULTS)}"
                )
        problems += [f"checked.{q} names no question" for q in checked if q not in questions]
        names = set()
        for row in sheet["frames"]:
            names.add(row["frame"])
            names |= {f"Z{row['frame'][1:]}.{i + 1}" for i in range(len(row["tiles"]))}
        findings = found.get("findings")
        if not isinstance(findings, list):
            findings = []
            problems.append("findings is missing")
        for index, item in enumerate(findings):
            problems += _finding_problems(index, item, questions, names, sheet["duration_s"])
            if isinstance(item, dict) and checked.get(item.get("q")) == "pass":
                problems.append(
                    f"findings[{index}] is under {item.get('q')}, which is checked pass"
                )
        if not isinstance(found.get("summary"), str):
            problems.append("summary is missing")
        if problems:
            raise AnimError("the answer is refused: " + "; ".join(problems))
        return Verdict(
            str(found["sheet"]), {q: checked[q] for q in questions}, findings, found["summary"]
        )


def _finding_problems(
    index: int, item: object, questions: list[str], names: set[str], duration: float
) -> list[str]:
    where = f"findings[{index}]"
    if not isinstance(item, dict):
        return [f"{where} is not an object"]
    problems = [
        f"{where}.{key} is missing"
        for key in ("q", "t_s", "where", "what", "severity", "frame")
        if key not in item
    ]
    if "q" in item and item["q"] not in questions:
        problems.append(f"{where}.q is {item['q']!r}, no question")
    if "severity" in item and item["severity"] not in SEVERITIES:
        problems.append(f"{where}.severity is {item['severity']!r}, not {', '.join(SEVERITIES)}")
    if "frame" in item and item["frame"] not in names:
        problems.append(f"{where}.frame is {item['frame']!r}, which the sheet does not list")
    t_s = item.get("t_s")
    if "t_s" in item and not (isinstance(t_s, int | float) and 0 <= t_s <= duration):
        problems.append(f"{where}.t_s is {t_s!r}, not a second of the take")
    return problems
