"""What the tests of `falkit review-page` share: a film on disk, its calls, the command, a page."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from fal_cmd_docs import Result, document_of, run
from fal_contract_docs import as_object, schema_errors
from fal_fetch_plan_docs import film_of, film_plan
from fal_ledger_docs import NOON, event
from fal_plan_cli_docs import TODAY
from fal_plan_docs import (
    CLIP,
    PIER,
    PLATE,
    VOICE,
    Call,
    Json,
    MakeFile,
    demo_marker,
    plate,
    request,
    shipped_models,
    voice,
)
from falkit.estimate import Estimator
from falkit.estimate_cli import EstimateCommand
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.plan_sources import PlanSources
from falkit.review_page_cli import ReviewPageCommand

WORK_BEGAN = NOON - 2 * 3600
DATA_HEAD = "window.REVIEW_DATA = window.REVIEW_DATA || {};\nwindow.REVIEW_DATA.fal = "
SHOTS = ("s01", "s02", "s03")
SPOKEN = {"text": "Good morning"}
FIX_STEP = "harbour-plate-fix1"
MENDED = {"prompt": "a pier at dawn, the second post standing on planks"}


class Opened:
    """Stands for the browser opener: remembers each page it was asked to open."""

    def __init__(self, works: bool = True) -> None:
        self.works = works
        self.pages: list[Path] = []

    def __call__(self, page: Path) -> bool:
        self.pages.append(page)
        return self.works


def harbour_requests() -> list[Json]:
    """A plate, three shots and a narration line, each with the folder and the link a film has."""
    shots = [request(id=shot, out=f"media/takes/{shot}", links={"shot_id": shot}) for shot in SHOTS]
    return [
        plate(id="harbour-plate", out="media/plates", links={"asset_id": "harbour-plate"}),
        *shots,
        voice(id="narration_s01", out="media/audio/voice", links={"narration_id": "s01"}),
    ]


def mending_request() -> Json:
    """The fix of the harbour plate: a picture of its own that says which request it repairs."""
    return plate(
        id=FIX_STEP,
        out="media/plates",
        input=MENDED,
        fixes="harbour-plate",
        links={"asset_id": "harbour-plate"},
    )


def redrawing_request(number: int = 1) -> Json:
    """A redraw of the shot s03: a take of its own that says which request it draws again."""
    step = f"s03-redraw{number}"
    return request(id=step, out=f"media/takes/{step}", redraws="s03", links={"shot_id": "s03"})


@dataclass(frozen=True)
class Film:
    """A film folder with the plan of its generation in drama/export/r1."""

    plan_file: Path

    @property
    def folder(self) -> Path:
        return film_of(self.plan_file)

    @property
    def review(self) -> Path:
        return self.folder / "review"

    @property
    def data_file(self) -> Path:
        return self.review / "data" / "fal.js"

    def call(self, step: str, n: int, state: str = "verified", minute: int = 0) -> Call:
        """The `n`-th call at the request, begun `minute` minutes in, with its file in the film."""
        endpoint, payload, folder, suffix = _shape_of(step)
        sent = {**payload, **({"end_user_id": demo_marker(step, n)} if endpoint == CLIP else {})}
        path = self.folder / folder / f"{step}-t{n}{suffix}"
        content = f"the file of {step} t{n}".encode()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return Call(
            f"toolu_{step}_{n}",
            endpoint,
            sent,
            state,
            started=WORK_BEGAN + 60 * minute,
            url=f"https://v3.fal.media/files/{step}-t{n}{suffix}",
            file_path=str(path),
            file_sha256=hashlib.sha256(content).hexdigest(),
        )

    def section(self) -> Json:
        """The fal section on disk, read as the page reads it, and checked against the schema."""
        text = self.data_file.read_text(encoding="utf-8")
        assert text.startswith(DATA_HEAD), "the data file does not start as the page expects"
        document = as_object(json.loads(text.removeprefix(DATA_HEAD).removesuffix(";\n")), "fal")
        assert schema_errors("review-page", document) == []
        return document

    def attempts(self) -> list[Json]:
        listed = self.section()["attempts"]
        assert isinstance(listed, list)
        return [as_object(each, "an attempt") for each in listed]

    def attempt(self, step: str, n: int) -> Json:
        found = [each for each in self.attempts() if (each["step"], each["n"]) == (step, n)]
        assert len(found) == 1, f"the section holds {len(found)} attempts for {step} t{n}"
        return found[0]

    def needs(self) -> list[Json]:
        listed = self.section()["needs"]
        assert isinstance(listed, list)
        return [as_object(each, "a need") for each in listed]


def _shape_of(step: str) -> tuple[str, Json, str, str]:
    """The endpoint, input, folder and file suffix of the request, as harbour_requests plans it."""
    if step == FIX_STEP:
        return PLATE, dict(MENDED), "media/plates", ".png"
    if step == "harbour-plate":
        return PLATE, dict(PIER), "media/plates", ".png"
    if step == "narration_s01":
        return VOICE, dict(SPOKEN), "media/audio/voice", ".mp3"
    return CLIP, {"duration": "4"}, f"media/takes/{step}", ".mp4"


def harbour_film(
    make_file: MakeFile, requests: Sequence[Json] | None = None, **changes: object
) -> Film:
    """The standard film: a 0.2 plan under drama/export/r1 that names the film folder."""
    plan_file = film_plan(make_file, *(requests or harbour_requests()), **changes)
    folder = film_of(plan_file)
    folder.mkdir(parents=True, exist_ok=True)
    return Film(plan_file)


def turned_away(call: Call, message: str) -> list[Event]:
    """The rows of a call that fal refused before any work, so that nothing was charged."""
    reservation = call.rows()[0]
    refusal = event(
        "refused",
        call.started + 1,
        tool_use_id=call.tool_use_id,
        phase="call",
        error={"kind": "content_policy", "message_redacted": message},
    )
    return [reservation, refusal]


def verdict_row(call: Call, verdict: str, reason: str | None = None) -> Event:
    """The `falkit review` row for the file the call fetched."""
    fields: dict[str, object] = {"file_sha256": call.file_sha256, "verdict": verdict}
    if reason is not None:
        fields["reason"] = reason
    return event("reviewed", call.started + 10, tool_use_id=call.tool_use_id, **fields)


def page_command(ledger: Ledger, opened: Opened) -> ReviewPageCommand:
    """The command on the shipped prices and schemas, a ledger of the test, and a fixed clock."""
    sources = PlanSources(models=shipped_models, ledger=lambda: ledger, today=lambda: TODAY)
    return ReviewPageCommand(sources, clock=lambda: NOON, opener=opened)


@dataclass(frozen=True)
class PageRig:
    """The command with the opener it was given, run the way the program runs it."""

    command: ReviewPageCommand
    opened: Opened

    def run(self, *argv: str) -> Result:
        return run(self.command, *argv)

    def write(self, film: Film, *more: str) -> Result:
        """The page written without opening it, for the plan of the film."""
        return self.run("--plan", str(film.plan_file), "--no-open", *more)


def estimated_total(film: Film) -> Json:
    """The total that `falkit estimate --plan` prints for the plan of the film."""
    command = EstimateCommand(estimator=lambda: Estimator(shipped_models(), lambda: TODAY))
    shown = document_of(run(command, "--plan", str(film.plan_file), "--json"))
    return as_object(shown["total"], "the total of the estimate")
