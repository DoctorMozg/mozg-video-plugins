"""The one-request plan that a recast writes: the take, a photo and the resolution."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from falkit.ledger_cli_write import Refusal
from falkit.media_forms import FILE_PREFIX
from falkit.plan_model import Plan, Step, id_problem
from falkit.recast_take import RECAST_ENDPOINT, SourceTake
from falkit.text import quoted

CONTRACT_VERSION = "0.2.0"


@dataclass(frozen=True)
class RecastRequest:
    """What a recast asks of fal: the take, the photo of the new face, the size, a prompt."""

    take: SourceTake
    photo: Path
    resolution: str
    prompt: str | None = None

    @property
    def id(self) -> str:
        return f"{self.take.step.id}-recast"


def _unplaced(step: Step) -> Refusal:
    return Refusal(
        f"{step.id} has no out, or its plan has no film_folder, so the plan does not say "
        "where the take lies and the recast would not land beside it"
    )


def landing_of(plan: Plan, step: Step) -> Path:
    """The folder that holds the take, and that the recast lands in as well."""
    folder = plan.folder_of(step)
    if folder is None:
        raise _unplaced(step)
    return folder


def file_form(path: Path, folder: Path) -> str:
    """The `@file:` text of a file, counted from the folder of the plan that holds the text."""
    return FILE_PREFIX + os.path.relpath(path, folder)


def recast_input(request: RecastRequest, folder: Path) -> dict[str, object]:
    """The input of the request; the safety checker is never named, so fal's own setting stands."""
    fields: dict[str, object] = {
        "video_url": file_form(request.take.file, folder),
        "reference_image_urls": [file_form(request.photo, folder)],
        "resolution": request.resolution,
    }
    if request.prompt is not None:
        fields["prompt"] = request.prompt
    return fields


def recast_document(plan: Plan, request: RecastRequest, folder: Path) -> dict[str, object]:
    """A new plan file for `folder`: one request that lands beside the take it was made from."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    if not isinstance(request, RecastRequest):
        raise ValueError(f"request must be a RecastRequest, got {quoted(request)}")
    if not isinstance(folder, Path) or not folder.is_absolute():
        raise ValueError(f"folder must be an absolute Path, got {quoted(folder)}")
    step = request.take.step
    film = plan.film()
    if film is None or step.out is None:
        raise _unplaced(step)
    problem = id_problem(request.id)
    if problem is not None:
        raise Refusal(f"the id {quoted(request.id)} of the recast {problem}")
    body: dict[str, object] = {
        "id": request.id,
        "kind": "video",
        "endpoint": RECAST_ENDPOINT,
        "input": recast_input(request, folder),
        "out": step.out,
    }
    if step.links.shot_id is not None:
        body["links"] = {"shot_id": step.links.shot_id}
    return {
        "contract_version": CONTRACT_VERSION,
        "plan_id": f"{plan.plan_id}-{request.id}",
        "project": plan.project,
        "film_folder": os.path.relpath(film, folder),
        "requests": [body],
    }
