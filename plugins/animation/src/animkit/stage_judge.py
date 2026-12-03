"""A/B judging of two stage frames against one reference. The sheet shows both candidates twice,
sides swapped, so a judge's pull to one side cancels; the recorder maps sides back to candidates
and counts a question whose answer follows the side as a tie."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict, cast

from PIL import Image, ImageDraw

from animkit.errors import AnimError
from animkit.stage_compare import StageComparer, flatten, matched, read_picture

LOG = logging.getLogger(__name__)

PANEL_HEIGHT = 480
PICKS = ("left", "right", "same")
Candidate = Literal["a", "b", "same"]


class StageQuestion(TypedDict):
    id: str
    name: str
    ask: str


ASKS = {
    ("S1", "layout"): "Which places the objects as the reference does: which objects, where in the "
    "frame, how big, and which stands in front of which?",
    (
        "S2",
        "camera",
    ): "Which matches the reference's camera: the height of the horizon, how steeply "
    "it looks down, how wide the lens is, how far it stands and so how big the objects are "
    "in the frame?",
    (
        "S3",
        "light",
    ): "Which matches the reference's light: where it comes from, how soft it is, how "
    "long and dark the shadows are, the contact shadows?",
    ("S4", "colour"): "Which matches the reference's palette and materials: hues, values, "
    "saturation and the finish of surfaces?",
    ("S5", "look"): "Which matches the reference's style: miniature, realistic or toon finish, "
    "outlines, grain, depth of field?",
    ("S6", "faults"): "Whatever the reference, which shows fewer faults a viewer would notice: "
    "floating or sunken objects, objects inside each other, a prop cut by the frame's edge, "
    "holes, black or stretched surfaces, clipped white?",
}
QUESTIONS: tuple[StageQuestion, ...] = tuple(
    {"id": key, "name": name, "ask": ask} for (key, name), ask in ASKS.items()
)
QUESTION_IDS = tuple(q["id"] for q in QUESTIONS)
# Plate P1 shows a on the left; P2 swaps the sides.
SIDES: dict[str, dict[str, Candidate]] = {
    "P1": {"left": "a", "right": "b", "same": "same"},
    "P2": {"left": "b", "right": "a", "same": "same"},
}


class StageSheetFile(TypedDict):
    sheet: str
    questions: list[str]
    plates: dict[str, str]
    a: str
    b: str
    reference: str
    at: float


class StageJudgeError(AnimError):
    """A sheet cannot be made or an answer is refused; the message names every fault."""


def plate(reference: Image.Image, left: Image.Image, right: Image.Image, title: str) -> Image.Image:
    width = round(reference.width * PANEL_HEIGHT / reference.height)
    page = Image.new("RGB", (width * 3 + 40, PANEL_HEIGHT + 50), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    for i, (panel, label) in enumerate(
        ((reference, "reference"), (left, "left"), (right, "right"))
    ):
        x = 10 + i * (width + 10)
        page.paste(panel.resize((width, PANEL_HEIGHT), Image.Resampling.LANCZOS), (x, 10))
        draw.text((x, PANEL_HEIGHT + 18), label, fill=(235, 235, 235))
    draw.text((page.width - 60, PANEL_HEIGHT + 18), title, fill=(160, 160, 160))
    return page


class StageSheetMaker:
    def __init__(self, comparer: StageComparer | None = None) -> None:
        self._comparer = comparer or StageComparer()

    def make(
        self,
        reference: Path,
        a: Path,
        b: Path,
        at: float,
        out: Path,
        *,
        published: Path | None = None,
    ) -> Path:
        """Writes plates P1 and P2, sheet.json and sheet.md into the new folder `out`."""
        if out.exists():
            raise StageJudgeError(f"{out} exists; a sheet goes into a new folder")
        ref = flatten(read_picture(reference))
        first = flatten(self._comparer.scene_frame(a, at))
        second = flatten(self._comparer.scene_frame(b, at))
        ref_a, shot_a = matched(ref, first)
        _, shot_b = matched(ref, second.resize(first.size, Image.Resampling.LANCZOS))
        digest = hashlib.sha256()
        for picture in (ref_a, shot_a, shot_b):
            digest.update(picture.tobytes())
        code = f"SJ-{digest.hexdigest()[:8]}"
        out.mkdir(parents=True)
        plate(ref_a, shot_a, shot_b, "P1").save(out / "plate-1.png")
        plate(ref_a, shot_b, shot_a, "P2").save(out / "plate-2.png")
        sheet: StageSheetFile = {
            "sheet": code,
            "questions": list(QUESTION_IDS),
            "plates": {"P1": "plate-1.png", "P2": "plate-2.png"},
            "a": a.name,
            "b": b.name,
            "reference": reference.name,
            "at": at,
        }
        (out / "sheet.json").write_text(json.dumps(sheet, indent=2) + "\n", encoding="utf-8")
        (out / "sheet.md").write_text(_markdown(code, published or out), encoding="utf-8")
        LOG.info("stage judge sheet %s in %s: a=%s, b=%s", code, out, a.name, b.name)
        return out / "sheet.md"


def _markdown(code: str, out: Path) -> str:
    asks = [f"- {q['id']} {q['name']}: {q['ask']}" for q in QUESTIONS]
    block = {
        "sheet": code,
        "plates": {p: {q: {"pick": "left", "why": "..."} for q in QUESTION_IDS} for p in SIDES},
        "summary": "one or two sentences",
    }
    return "\n".join([
        f"# Stage judge sheet {code}",
        "",
        "Each plate shows the reference and two candidate frames of one stage, left and right. "
        "Answer every question for each plate on its own: `left`, `right` or `same` when neither "
        "is closer, with a short reason that names what was seen.",
        "",
        "## Plates",
        f"- P1: {out / 'plate-1.png'}",
        f"- P2: {out / 'plate-2.png'}",
        "",
        "## Questions",
        *asks,
        "",
        "## Answer",
        "```json",
        json.dumps(block, indent=2),
        "```",
        "",
    ])  # fmt: skip


@dataclass(frozen=True)
class StageVerdict:
    sheet: str
    results: dict[str, Literal["a", "b", "tie"]]
    flipped: tuple[str, ...]
    reasons: dict[str, str]
    summary: str

    @property
    def winner(self) -> Literal["a", "b", "tie"]:
        wins_a = sum(1 for r in self.results.values() if r == "a")
        wins_b = sum(1 for r in self.results.values() if r == "b")
        return "a" if wins_a > wins_b else "b" if wins_b > wins_a else "tie"

    def lines(self) -> list[str]:
        names = {q["id"]: q["name"] for q in QUESTIONS}
        rows = [
            f"{q} {names[q]}: {r}{' (flipped with the sides)' if q in self.flipped else ''}"
            f" - {self.reasons[q]}"
            for q, r in self.results.items()
        ]
        return [f"sheet {self.sheet}: winner {self.winner}", *rows, self.summary]

    def as_json(self) -> dict[str, object]:
        return {
            "sheet": self.sheet,
            "winner": self.winner,
            "results": self.results,
            "flipped": list(self.flipped),
            "summary": self.summary,
        }


class StageJudgeRecorder:
    def record(self, folder: Path, answer: str) -> StageVerdict:
        """Checks the answer against the sheet and writes answer.json and verdict.json beside it."""
        verdict, found = self.validate(folder, answer)
        (folder / "answer.json").write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
        (folder / "verdict.json").write_text(
            json.dumps(verdict.as_json(), indent=2) + "\n", encoding="utf-8"
        )
        LOG.info("stage verdict %s: winner %s", verdict.sheet, verdict.winner)
        return verdict

    def validate(self, folder: Path, answer: str) -> tuple[StageVerdict, dict[str, object]]:
        """Read an answer and validate it without changing the judge sheet."""
        try:
            sheet = cast(
                StageSheetFile, json.loads((folder / "sheet.json").read_text(encoding="utf-8"))
            )
        except (OSError, json.JSONDecodeError) as error:
            raise StageJudgeError(f"no stage judge sheet in {folder}: {error}") from error
        try:
            found = json.loads(answer)
        except json.JSONDecodeError as error:
            raise StageJudgeError(f"the answer is not JSON: {error}") from error
        verdict = checked(sheet, found)
        return verdict, cast("dict[str, object]", found)


def checked(sheet: StageSheetFile, found: object) -> StageVerdict:
    if not isinstance(found, dict):
        raise StageJudgeError("the answer is refused: it must be one JSON object")
    problems: list[str] = []
    if found.get("sheet") != sheet["sheet"]:
        problems.append(f"sheet is {found.get('sheet')!r}, the sheet is {sheet['sheet']}")
    plates = found.get("plates")
    if not isinstance(plates, dict):
        plates = {}
        problems.append("plates is missing")
    problems += [f"plates.{p} names no plate" for p in plates if p not in SIDES]
    picks: dict[str, dict[str, Candidate]] = {}
    reasons: dict[str, str] = {}
    for name, sides in SIDES.items():
        answers = plates.get(name)
        if not isinstance(answers, dict):
            problems.append(f"plates.{name} is missing")
            continue
        problems += [
            f"plates.{name}.{q} names no question" for q in answers if q not in QUESTION_IDS
        ]
        picks[name] = {}
        for q in QUESTION_IDS:
            item = answers.get(q)
            where = f"plates.{name}.{q}"
            if not isinstance(item, dict):
                problems.append(f"{where} is missing")
                continue
            if item.get("pick") not in PICKS:
                problems.append(
                    f"{where}.pick is {item.get('pick')!r}, not one of {', '.join(PICKS)}"
                )
            else:
                picks[name][q] = sides[item["pick"]]
            why = item.get("why")
            if not isinstance(why, str) or not why.strip():
                problems.append(f"{where}.why is missing")
            elif name == "P1":
                reasons[q] = why.strip()
    if not isinstance(found.get("summary"), str):
        problems.append("summary is missing")
    if problems:
        raise StageJudgeError("the answer is refused: " + "; ".join(problems))
    results: dict[str, Literal["a", "b", "tie"]] = {}
    flipped: list[str] = []
    for q in QUESTION_IDS:
        first, second = picks["P1"][q], picks["P2"][q]
        if first == second and first != "same":
            results[q] = first
        else:
            results[q] = "tie"
            if {first, second} == {"a", "b"}:
                flipped.append(q)
    return StageVerdict(str(found["sheet"]), results, tuple(flipped), reasons, found["summary"])
