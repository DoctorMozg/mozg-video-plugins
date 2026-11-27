"""A film folder with a plan, fetched takes and a photo: where the recast tests start from."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_media_check_docs import ProbeByName
from fal_plan_cli_docs import PutRows
from fal_plan_docs import CLIP, FILE_URL, Call, Json, MakeFile, demo_marker, rows_of, shipped_models
from falkit.cli import build_parser, execute
from falkit.fetch_process import ProcessResult
from falkit.ledger import Ledger
from falkit.plan_sources import PlanSources
from falkit.recast_cli import RecastCommand
from falkit.upload_records import UploadRecords

DAY = date(2026, 11, 2)
REQUEST = "s09"
H3_TEXT = "minimax/h3-max/text-to-video"
PHOTO = "face.jpg"
PLAN_FOLDER = "film/drama/export/r1"
TAKE_FOLDER = "film/media/takes/s09"
# A large JPEG: ffprobe reads it through the image2 demuxer and gives it the length of one frame.
A_JPEG = probed(
    probe_document(
        [
            video_stream(
                width=1024, height=1024, codec_name="mjpeg", nb_frames="N/A", duration="N/A"
            )
        ],
        format_name="image2",
        duration="0.040000",
    )
)


def a_clip_of(seconds: float) -> ProcessResult:
    """What ffprobe prints for a clip with sound that lasts this many seconds."""
    length = f"{seconds:f}"
    return probed(probe_document([video_stream(duration=length), audio_stream()], duration=length))


@dataclass(frozen=True)
class Try:
    """One call at the request: how it stands in the ledger, and what its file holds."""

    state: str = "verified"
    seconds: float = 10.0
    probe: ProcessResult | None = None
    # False for a call whose fetch recorded no file at all.
    recorded: bool = True


@dataclass(frozen=True)
class Film:
    """What the rig laid out: the plan file, the photo, the takes by their number."""

    plan: Path
    photo: Path
    root: Path
    takes: dict[int, Path]
    calls: tuple[Call, ...]

    @property
    def folder(self) -> Path:
        return self.plan.parent


def plan_document(
    shot_id: str | None = REQUEST, out: str | None = "media/takes/s09", endpoint: str = CLIP
) -> Json:
    """A plan of one clip in a film's drama/export/r1 folder: a Seedance one unless told else."""
    step: Json = {
        "id": REQUEST,
        "kind": "video",
        "endpoint": endpoint,
        "input": {"prompt": "a harbour at dawn", "duration": "5"},
    }
    if endpoint == H3_TEXT:
        step["input"] = {
            "prompt": "a harbour at dawn",
            "duration": 5,
            "prompt_expansion_mode": "balanced",
        }
    if shot_id is not None:
        step["links"] = {"shot_id": shot_id}
    if out is not None:
        step["out"] = out
    document: Json = {
        "contract_version": "0.2.0",
        "plan_id": "harbour",
        "project": "harbour",
        "defaults": {"aspect_ratio": "9:16"},
        "requests": [step],
    }
    if out is not None:
        document["film_folder"] = "../../.."
    return document


def sent_for(document: Json, number: int) -> Json:
    """What the only request of the plan sends as its `number`-th call: a Seedance one is marked."""
    step = document["requests"][0]  # type: ignore[index]
    sent: Json = {**step["input"], "aspect_ratio": "9:16"}
    if step["endpoint"] == CLIP:
        sent["end_user_id"] = demo_marker(REQUEST, number, "harbour")
    return sent


def lay_film(
    make_file: MakeFile,
    tries: Sequence[Try] = (Try(),),
    document: Json | None = None,
    photo_probe: ProcessResult = A_JPEG,
) -> tuple[Film, ProbeByName]:
    """Writes the plan, one file for each try and the photo; ffprobe answers by their names."""
    document = document or plan_document()
    plan = make_file(f"{PLAN_FOLDER}/plan.json", json.dumps(document))
    root = plan.parents[3]
    answers: dict[str, ProcessResult] = {PHOTO: photo_probe}
    takes: dict[int, Path] = {}
    calls: list[Call] = []
    for number, each in enumerate(tries, 1):
        file = make_file(f"{TAKE_FOLDER}/{REQUEST}-t{number}.mp4", f"take {number}")
        takes[number] = file
        answers[file.name] = each.probe or a_clip_of(each.seconds)
        calls.append(
            Call(
                f"c{number}",
                str(document["requests"][0]["endpoint"]),  # type: ignore[index]
                sent_for(document, number),
                state=each.state,
                started=100.0 + number,
                url=FILE_URL if each.recorded else None,
                file_path=str(file),
            )
        )
    face = make_file(PHOTO, b"the face")
    return Film(plan, face, root, takes, tuple(calls)), ProbeByName(answers)


def sources_for(ledger: Ledger, uploads: UploadRecords, probe: ProbeByName) -> PlanSources:
    """The plan sources on the shipped prices and schemas, a calendar after the price checks."""
    return PlanSources(
        models=shipped_models,
        ledger=lambda: ledger,
        today=lambda: DAY,
        uploads=lambda: uploads,
        runner=lambda: probe,
    )


@dataclass(frozen=True)
class Outcome:
    status: int
    out: str
    err: str


def run_recast(sources: PlanSources, *argv: str) -> Outcome:
    command = RecastCommand(sources)
    args = build_parser([command]).parse_args(["recast", *argv])
    out, err = io.StringIO(), io.StringIO()
    status = execute(command, args, out, err)
    return Outcome(status, out.getvalue(), err.getvalue())


@dataclass(frozen=True)
class Rig:
    """A laid film with the command ready to run on it."""

    film: Film
    sources: PlanSources
    probe: ProbeByName

    def recast(
        self,
        *extra: str,
        take: str = REQUEST,
        photo: Path | None = None,
        resolution: str = "1080P",
        out: str = "recast.json",
    ) -> Outcome:
        """Runs `falkit recast` with the usual arguments; `extra` adds options such as --attempt."""
        argv = [
            str(self.film.plan),
            "--take",
            take,
            "--photo",
            str(photo or self.film.photo),
            "--resolution",
            resolution,
            "--out",
            str(self.film.folder / out),
            *extra,
        ]
        return run_recast(self.sources, *argv)


def rig_on(
    make_file: MakeFile, ledger: Ledger, uploads: UploadRecords, put_rows: PutRows, **laid: object
) -> Rig:
    film, probe = lay_film(make_file, **laid)  # type: ignore[arg-type]
    put_rows(*rows_of(*film.calls))
    return Rig(film, sources_for(ledger, uploads, probe), probe)
