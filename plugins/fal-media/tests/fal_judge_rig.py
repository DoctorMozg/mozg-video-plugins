"""A laid film for the judge tests: the plan file, the files its calls fetched, the command."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from fal_media_check_docs import A_PICTURE, ProbeByName
from fal_plan_cli_docs import PutRows
from fal_plan_docs import Call, Json, MakeFile, demo_marker, parsed, rows_of, shipped_models
from fal_recast_docs import Outcome, a_clip_of
from fal_upload_records_docs import upload_file
from falkit.cli import build_parser, execute
from falkit.face_models import FaceModels
from falkit.fetch_process import ProcessResult
from falkit.journal_rows import Head, Row
from falkit.journal_store import Journal
from falkit.judge_cli import JudgeCommand
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_motion_file import write_motion
from falkit.judge_sheet import Sheet, build_sheet
from falkit.judge_take_scan import TakeScan
from falkit.ledger import Ledger
from falkit.media_forms import FILE_PREFIX
from falkit.ml_packages import MissingPackageError
from falkit.plan_input import REF_PREFIX, episode_scope, references_in
from falkit.plan_schema import PlanSchemas
from falkit.plan_sources import PlanSources
from falkit.request_hash import input_sha256
from falkit.upload_records import UploadRecords

DAY = date(2026, 11, 2)
FILM = "film/drama/export/r1"
MEDIA = "film/media"
LINKS = "https://v3.fal.media/files"


@dataclass(frozen=True)
class Laid:
    """A call at one request, in the state given, with the file it fetched."""

    step: str
    kind: str = "picture"
    state: str = "verified"
    seconds: float = 3.0
    # False for a call whose fetch recorded no file at all.
    recorded: bool = True
    # The bytes of the file, when the test needs a real one for ffmpeg; else a few words.
    content: bytes | None = None
    # How many pictures the call made; the ones after the first lie at `<step>#<try>.<n>`.
    images: int = 1


def digest_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def probe_of(laid: Laid) -> ProcessResult:
    return A_PICTURE if laid.kind == "picture" else a_clip_of(laid.seconds)


def payload_of(document: Json, step_id: str, links: Mapping[str, str]) -> Json:
    """What the request sends once each reference string is replaced by the link it stands for."""
    for each in document["requests"]:  # type: ignore[attr-defined]
        if each["id"] == step_id:
            text = json.dumps(each["input"])
            for token, link in links.items():
                text = text.replace(json.dumps(token), json.dumps(link))
            return json.loads(text)  # type: ignore[no-any-return]
    raise AssertionError(f"the document has no request {step_id}")


@dataclass
class JudgeRig:
    """A laid film with the `judge` command ready to run on it."""

    folder: Path
    plan_path: Path
    document: Json
    files: dict[str, Path]
    calls: list[Call]
    sources: PlanSources
    probe: ProbeByName
    answers: dict[str, ProcessResult]
    journal: Journal
    make_file: MakeFile
    ledger: Ledger
    put_rows: PutRows
    uploads: UploadRecords
    # The links of local files a test has recorded as uploaded, by the `@file:` string.
    uploaded: dict[str, str] = field(default_factory=dict)
    # A test that wants the journal to fail sets this.
    journal_factory: Callable[[], Journal] | None = None
    _tries: dict[str, int] = field(default_factory=dict)

    def run(self, *argv: str) -> Outcome:
        command = JudgeCommand(self.sources, self.journal_factory or (lambda: self.journal))
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                args = build_parser([command]).parse_args(["judge", *argv])
            status = execute(command, args, out, err)
        except SystemExit as stop:
            # argparse ends the process on a bad command line; the test sees the exit code.
            return Outcome(int(str(stop.code)), out.getvalue(), err.getvalue())
        return Outcome(status, out.getvalue(), err.getvalue())

    def sheet(self, step: str, *extra: str) -> Outcome:
        return self.run("sheet", str(self.plan_path), "--step", step, *extra)

    def sheet_json(self, step: str, *extra: str) -> Json:
        done = self.sheet(step, "--json", *extra)
        assert done.status == 0, done.err
        return json.loads(done.out)  # type: ignore[no-any-return]

    def record(self, step: str, answer: Path, *extra: str) -> Outcome:
        return self.run(
            "record", str(self.plan_path), "--step", step, "--answer", str(answer), *extra
        )

    def fix(self, step: str, answer: Path, *extra: str) -> Outcome:
        return self.run("fix", str(self.plan_path), "--step", step, "--answer", str(answer), *extra)

    def redraw(self, step: str, answer: Path, *extra: str) -> Outcome:
        return self.run(
            "redraw", str(self.plan_path), "--step", step, "--answer", str(answer), *extra
        )

    def write_answer(self, document: Json, name: str = "answer.json") -> Path:
        return self.make_file(f"{FILM}/{name}", json.dumps(document))

    def plan_text(self) -> str:
        return self.plan_path.read_text(encoding="utf-8")

    def plan_now(self) -> Json:
        return json.loads(self.plan_text())  # type: ignore[no-any-return]

    def request_now(self, step_id: str) -> Json:
        for each in self.plan_now()["requests"]:  # type: ignore[attr-defined]
            if each["id"] == step_id:
                return each  # type: ignore[no-any-return]
        raise AssertionError(f"the plan has no request {step_id}")

    def lay(self, *laid: Laid) -> None:
        """Fetches the calls: a file for each, a ledger call, and ffprobe's answer by file name."""
        # A fix adds requests to the file, so the plan is read again each time.
        self.document = self.plan_now()
        for each in laid:
            number = self._tries.get(each.step, 0) + 1
            self._tries[each.step] = number
            suffix = "png" if each.kind == "picture" else "mp4"
            content = each.content or f"{each.step} try {number}".encode()
            file = self.make_file(f"{MEDIA}/{each.step}-t{number}.{suffix}", content)
            self.files[f"{each.step}#{number}"] = file
            self.answers[file.name] = probe_of(each)
            link = f"{LINKS}/{each.step}-{number}.{suffix}"
            urls = {
                f"{REF_PREFIX}{name}": _link_of(self.calls, name)
                for name in _targets(self.document, each.step)
            }
            more: list[tuple[str, str, str]] = []
            for image in range(2, each.images + 1):
                body = f"{each.step} try {number} image {image}".encode()
                extra = self.make_file(f"{MEDIA}/{each.step}-t{number}-{image}.{suffix}", body)
                self.files[f"{each.step}#{number}.{image}"] = extra
                self.answers[extra.name] = probe_of(each)
                more.append(
                    (str(extra), digest_of(body), f"{LINKS}/{each.step}-{number}-{image}.{suffix}")
                )
            self.calls.append(
                Call(
                    f"{each.step}-c{number}",
                    _endpoint_of(self.document, each.step),
                    self._payload(each.step, number, urls | self.uploaded),
                    state=each.state,
                    started=100.0 + len(self.calls),
                    url=link if each.recorded else None,
                    file_path=str(file),
                    file_sha256=digest_of(content),
                    more_files=tuple(more),
                )
            )
        self.put_rows(*rows_of(*self.calls[-len(laid) :]))

    def journal_fetch(self, step: str, number: int = 1) -> None:
        """The journal rows `falkit fetch --plan` files for a call: what it sent, then its file."""
        call = next(each for each in self.calls if each.tool_use_id == f"{step}-c{number}")
        head = Head(
            call.tool_use_id, call.endpoint, step_id=step, plan_id=str(self.document["plan_id"])
        )
        sent: Json = {
            "tool": "submit_job",
            "input": dict(call.payload),
            "input_sha256": input_sha256(call.payload),
        }
        outcome: Json = {
            "result": "verified",
            "files": [{"path": call.file_path, "sha256": call.file_sha256}],
            "take": number,
        }
        self.journal.add("sent", head, sent)
        self.journal.add("outcome", head, outcome)

    def reword(self, step: str, prompt: str) -> None:
        """Changes the prompt of a request in the plan file, as an edit after the fetch would."""
        document = self.plan_now()
        requests = document["requests"]
        assert isinstance(requests, list)
        for each in requests:
            if each["id"] == step:
                each["input"]["prompt"] = prompt
        self.plan_path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")

    def keep_scan(self, step: str, scan: TakeScan, number: int = 1) -> Path:
        """Keeps a scan beside the fetched take, as `judge sheet` does after scanning it."""
        file = self.files[f"{step}#{number}"]
        return write_motion(file, digest_of(file.read_bytes()), scan)

    def take_sheet(self, step: str, scan: TakeScan) -> Sheet:
        """The sheet of a take as the plan stands now, for the scan given."""
        plan = parsed(self.plan_now())
        found = plan.step(step)
        assert found is not None, f"the plan has no request {step}"
        return build_sheet(plan, found, take=TakeFacts(scan, plan_layout(scan)))

    def verdicts(self) -> list[Row]:
        """The verdict rows of the journal, oldest first."""
        return [row for row in self.journal.read().rows if row.kind == "verdict"]

    def record_of(self, file: Path) -> dict[str, Any]:
        """The `.judge.json` beside a fetched file."""
        text = file.with_name(file.name + ".judge.json").read_text(encoding="utf-8")
        record: dict[str, Any] = json.loads(text)
        return record

    def _payload(self, step_id: str, number: int, links: Mapping[str, str]) -> Json:
        """What the call sent: a video request carries the marker that tells its tries apart,
        in the seed where its endpoint has no `end_user_id`."""
        sent = payload_of(self.document, step_id, links)
        if _field_of(self.document, step_id, "kind") == "video":
            slot = PlanSchemas(self.sources.schemas()).marker_slot(
                str(_endpoint_of(self.document, step_id))
            )
            if slot is None or slot.seeds is None:
                sent["end_user_id"] = demo_marker(step_id, number)
            else:
                sent[slot.field] = slot.scoped(episode_scope(str(self.document["plan_id"]))).value(
                    step_id, number
                )
        return sent

    def upload(self, path: Path, url: str) -> None:
        """Records that the file went up, so a request that names it as `@file:` can be matched."""
        upload_file(self.uploads, path, url)
        self.uploaded[f"{FILE_PREFIX}{path}"] = url

    def add_file(self, name: str, content: bytes, probe: ProcessResult = A_PICTURE) -> Path:
        """A file outside the ledger, for `--file`."""
        file = self.make_file(f"{MEDIA}/{name}", content)
        self.answers[file.name] = probe
        return file


def _targets(document: Json, step_id: str) -> list[str]:
    for each in document["requests"]:  # type: ignore[attr-defined]
        if each["id"] == step_id:
            return list(dict.fromkeys(ref.target for ref in references_in(each["input"])))
    return []


def _link_of(calls: list[Call], step_id: str) -> str:
    found = [call for call in calls if call.tool_use_id.startswith(f"{step_id}-c") and call.url]
    assert found, f"no call at {step_id} has a link yet; lay it first"
    return found[-1].url or ""


def _field_of(document: Json, step_id: str, name: str) -> str:
    for each in document["requests"]:  # type: ignore[attr-defined]
        if each["id"] == step_id:
            return str(each[name])
    raise AssertionError(f"the document has no request {step_id}")


def _endpoint_of(document: Json, step_id: str) -> str:
    return _field_of(document, step_id, "endpoint")


def _no_face_models() -> FaceModels:
    """No weights in a test: a person's face picture is then named as not measured."""
    raise MissingPackageError("the face models are not loaded in this test")


def build_rig(
    make_file: MakeFile,
    ledger: Ledger,
    uploads: UploadRecords,
    put_rows: PutRows,
    journal: Journal,
    document: Json,
) -> JudgeRig:
    path = make_file(f"{FILM}/plan.json", json.dumps(document, indent=2) + "\n")
    answers: dict[str, ProcessResult] = {}
    probe = ProbeByName(answers)
    sources = PlanSources(
        models=shipped_models,
        ledger=lambda: ledger,
        today=lambda: DAY,
        uploads=lambda: uploads,
        runner=lambda: probe,
        faces=_no_face_models,
    )
    return JudgeRig(
        folder=path.parent,
        plan_path=path,
        document=copy.deepcopy(document),
        files={},
        calls=[],
        sources=sources,
        probe=probe,
        answers=answers,
        journal=journal,
        make_file=make_file,
        ledger=ledger,
        put_rows=put_rows,
        uploads=uploads,
    )
