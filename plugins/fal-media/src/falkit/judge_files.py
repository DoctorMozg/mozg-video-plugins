"""The file the judge looks at, and the reference pictures its request was made from."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.config import MAX_DOWNLOAD_BYTES
from falkit.fetch_attempt import attempt_of
from falkit.fetch_process import ProcessRunner
from falkit.judge_labels import label_at, reference_texts, root_text
from falkit.judge_sent import SentCalls, SentRequest, looked_for, sent_by
from falkit.judge_sent_input import LinkTracer
from falkit.ledger_cli_write import Refusal
from falkit.ledger_entry import Entry
from falkit.media_files import CONTENT_TYPES, sha256_of
from falkit.media_forms import FileForm, FormError, FrameForm, read_form, seconds_text
from falkit.media_kinds import PICTURE, VIDEO, MediaKind
from falkit.media_links import local_path
from falkit.media_look import look_at, named
from falkit.plan_input import REF_PREFIX, forms_in, split_ref, strings_in
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus, StepStatus, Take
from falkit.text import clipped, quoted
from falkit.upload_records import Records

LOG = logging.getLogger(__name__)

# The request kind, and the kind of file the judge can look at for it.
_WANTED: Mapping[str, MediaKind] = {"image": PICTURE, "video": VIDEO}
_FETCHED = ("fetched", "verified")
_IDS_SHOWN = 8
_ID_CHARS = 40


@dataclass(frozen=True)
class JudgedFile:
    """The file under judgement; `entry` is the call it came from, None for an outside file."""

    path: Path
    sha256: str
    kind: MediaKind
    entry: Entry | None
    attempt: int | None
    duration_s: float | None = None
    # Set where the call no longer matches the request, so the take is judged as it was sent.
    sent: SentRequest | None = None


@dataclass(frozen=True)
class ReferenceFile:
    """A picture the request was made from; `problem` says why it cannot be listed."""

    label: str
    source: str
    request: str | None
    path: Path | None
    problem: str | None = None
    # A video among the inputs, which the sheet shows by a strip of its frames drawn from it.
    video: Path | None = None
    # What the picture of a video is: its frames, and the seconds they were taken at.
    frames: str | None = None


def _item(status: PlanStatus, step_id: str) -> StepStatus:
    found = status.status_of(step_id)
    if found is None:
        ids = ", ".join(clipped(each.id, _ID_CHARS) for each in status.plan.steps[:_IDS_SHOWN])
        more = ", ..." if len(status.plan.steps) > _IDS_SHOWN else ""
        raise Refusal(f"the plan has no request {quoted(step_id)}; its requests are {ids}{more}")
    return found


class _NoTake(Refusal):
    """The request has no call to judge; the journal may still know one."""


@dataclass(frozen=True)
class _Located:
    path: Path
    entry: Entry | None
    number: int | None


def _tries(item: StepStatus) -> list[tuple[int, Take]]:
    found = [(attempt_of(item.step.id, take.entry, item.entries), take) for take in item.takes]
    return sorted(found, key=lambda each: (each[1].entry.started_at, each[1].entry.tool_use_id))


def _chosen(item: StepStatus, attempt: int | None) -> tuple[int, Entry]:
    tries = _tries(item)
    if attempt is None:
        best = item.chosen
        if best is None:
            raise _NoTake(
                f"{item.step.id} has no call in the ledger: there is nothing to judge yet"
            )
        number = next(n for n, take in tries if take is best)
        return number, best.entry
    named_try = [each for each in tries if each[0] == attempt]
    if not named_try:
        held = ", ".join(str(n) for n, take in tries if take.entry.state in _FETCHED) or "none"
        raise _NoTake(f"{item.step.id} has no try {attempt}; the fetched tries are {held}")
    number, take = named_try[-1]
    return number, take.entry


def _recorded_path(item: StepStatus, number: int, entry: Entry, image: int | None) -> Path:
    if entry.state not in _FETCHED:
        raise Refusal(
            f"try {number} of {item.step.id} is {entry.state}; fetch it with "
            f"`falkit fetch {entry.tool_use_id} --out DIR` before it is judged"
        )
    recorded = [record.get("path") for record in entry.files]
    paths = [Path(each) for each in recorded if isinstance(each, str) and each.strip()]
    if not paths:
        raise Refusal(f"the ledger records no file for try {number} of {item.step.id}")
    if image is not None:
        if image > len(paths):
            raise Refusal(
                f"try {number} of {item.step.id} has no image {image}; it made {len(paths)}"
            )
        return paths[image - 1]
    if len(paths) > 1:
        listed = ", ".join(named(path) for path in paths)
        raise Refusal(
            f"try {number} of {item.step.id} made {len(paths)} files ({listed}); "
            "name the one to judge with --file, or with --image N where the command has it"
        )
    return paths[0]


def _entry_holding(item: StepStatus, digest: str) -> Entry | None:
    for entry in item.entries:
        if any(record.get("sha256") == digest for record in entry.files):
            return entry
    return None


def _all_entries(status: PlanStatus) -> tuple[Entry, ...]:
    """Every call the ledger has, those of the plan's requests and the ones that match none."""
    return (*(entry for item in status.steps for entry in item.entries), *status.ad_hoc)


def _entry_anywhere(status: PlanStatus, digest: str) -> Entry | None:
    """A call of the ledger that fetched a file with these bytes, whichever request it was for."""
    for entry in _all_entries(status):
        if any(record.get("sha256") == digest for record in entry.files):
            return entry
    return None


def _check_recorded(entry: Entry, path: Path, digest: str) -> None:
    """The verdict is filed against the bytes that were seen, so a changed file is refused."""
    for record in entry.files:
        recorded = record.get("sha256")
        if record.get("path") == str(path) and isinstance(recorded, str) and recorded != digest:
            raise Refusal(
                f"{named(path)} is no longer the file the ledger recorded (sha256 begins "
                f"{recorded[:12]}, the file's begins {digest[:12]}); judge the fetched file, "
                "or pass a converted copy with --file"
            )


def _by_request(
    status: PlanStatus,
    item: StepStatus,
    attempt: int | None,
    calls: SentCalls | None,
    image: int | None,
) -> _Located:
    """The chosen take or the named try; failing that, the call the journal ties to the request."""
    try:
        number, entry = _chosen(item, attempt)
    except _NoTake as missing:
        recalled = _called_by_journal(status, item, attempt, calls)
        if recalled is None:
            hint = looked_for(status.plan.plan_id, item, status.outputs)
            raise Refusal(f"{missing}; {hint}") from missing
        entry = recalled
        number = attempt_of(item.step.id, entry, (*item.entries, entry))
        LOG.info(
            "%s: no call matches the request, so try %d is the journal's", item.step.id, number
        )
    return _Located(_recorded_path(item, number, entry, image), entry, number)


def _called_by_journal(
    status: PlanStatus, item: StepStatus, attempt: int | None, calls: SentCalls | None
) -> Entry | None:
    """The call the journal tied to the request at the fetch, which a reworded prompt keeps."""
    found = None if calls is None else calls.of_step(status.plan.plan_id, item.step.id, attempt)
    if found is None:
        return None
    return next((e for e in _all_entries(status) if e.tool_use_id == found.call), None)


def find_file(
    status: PlanStatus,
    step_id: str,
    runner: ProcessRunner,
    attempt: int | None = None,
    file: Path | None = None,
    calls: SentCalls | None = None,
    uploads: Callable[[], Records | None] | None = None,
    image: int | None = None,
) -> JudgedFile:
    """The file of the request's chosen fetched take, of try `attempt`, or `file` itself; `image`
    (from 1) picks one of the files a call that made several recorded.

    A call that no longer matches the request, because its prompt was reworded, is found by the
    journal (or by the file's bytes) and judged as it was sent; `calls` is that journal, and
    `uploads` reads the records that tie a sent link back to a local file.
    """
    if attempt is not None and file is not None:
        raise ValueError("--attempt and --file name the file in two ways; pass one")
    if image is not None and file is not None:
        raise ValueError("--image and --file name the file in two ways; pass one")
    item = _item(status, step_id)
    wanted = _WANTED.get(item.step.kind)
    if wanted is None:
        raise Refusal(f"{step_id} makes {item.step.kind}; the judge looks at pictures and videos")
    located = (
        _Located(file, None, None)
        if file is not None
        else _by_request(status, item, attempt, calls, image)
    )
    path, entry, number = located.path, located.entry, located.number
    look = look_at(path, MAX_DOWNLOAD_BYTES, runner)
    if look.kind is None or look.found is None:
        raise Refusal(look.problem or f"{named(path)} could not be looked at")
    if look.kind != wanted:
        raise Refusal(f"{named(path)} is a {look.kind}, and {step_id} makes {item.step.kind}")
    digest, _ = sha256_of(path)
    if entry is not None:
        _check_recorded(entry, path, digest)
    else:
        entry = _entry_holding(item, digest) or _entry_anywhere(status, digest)
        number = None if entry is None else attempt_of(item.step.id, entry, (*item.entries, entry))
    sent = (
        None
        if entry is None or calls is None
        else sent_by(calls, item, entry.tool_use_id, _tracer(status, calls, uploads))
    )
    LOG.info("judging %s of %s (try %s)", path.name, step_id, number)
    return JudgedFile(path, digest, wanted, entry, number, look.found.probe.duration_s, sent)


def _tracer(
    status: PlanStatus, calls: SentCalls, uploads: Callable[[], Records | None] | None
) -> LinkTracer:
    def journal_step(call: str) -> str | None:
        found = calls.get(call)
        return None if found is None else found.step_id

    return LinkTracer(status.steps, _all_entries(status), journal_step, uploads or _no_uploads)


def _no_uploads() -> Records | None:
    return None


def _is_picture(path: Path) -> bool:
    return CONTENT_TYPES.get(path.suffix.lower(), "").startswith("image/")


def _is_video(path: Path) -> bool:
    return CONTENT_TYPES.get(path.suffix.lower(), "").startswith("video/")


def _fetched_picture(item: StepStatus, label: str, source: str, image: int) -> ReferenceFile:
    best = item.chosen
    request = item.step.id
    if best is None or best.entry.state not in _FETCHED:
        return ReferenceFile(label, source, request, None, f"{request} has no fetched file")
    return _picture_in(best.entry, label, source, request, image)


def _sent_picture(
    status: PlanStatus, label: str, source: str, request: str, link: str
) -> ReferenceFile | None:
    """The fetched picture behind a link the take was sent, which a reworded frame no longer is."""
    for entry in _all_entries(status):
        if entry.state in _FETCHED and any(output.url == link for output in entry.urls):
            links = [output.url for output in entry.urls]
            found = _picture_in(entry, label, source, request, links.index(link) + 1)
            if found.path is not None:
                LOG.info("%s is the picture of %s, as the take was sent", label, entry.tool_use_id)
                return found
    return None


def _picture_in(
    entry: Entry, label: str, source: str, request: str, image: int = 1
) -> ReferenceFile:
    recorded_paths = [
        record.get("path")
        for record in entry.files
        if isinstance(record.get("path"), str) and str(record.get("path")).strip()
    ]
    if not recorded_paths:
        return ReferenceFile(label, source, request, None, f"{request} has no fetched file")
    if image > len(recorded_paths):
        made = len(recorded_paths)
        noun = "picture" if made == 1 else "pictures"
        reason = f"{request} made {made} {noun}, so it has no picture {image}"
        return ReferenceFile(label, source, request, None, reason)
    path = Path(str(recorded_paths[image - 1]))
    if not _is_picture(path):
        return ReferenceFile(label, source, request, None, f"{named(path)} is not a picture")
    if not path.is_file():
        return ReferenceFile(label, source, request, None, f"{named(path)} does not exist")
    return ReferenceFile(label, source, request, path)


def _cut_frame(
    status: PlanStatus, label: str, form: FrameForm, uploads: Callable[[], Records | None]
) -> ReferenceFile:
    """The PNG cut from the fetched take of another request: the upload of it names its bytes."""
    text, request = form.text, form.source
    target = status.status_of(request)
    if target is None:
        return ReferenceFile(label, text, None, None, "no request has that id")
    if target.step.kind != "video":
        kind = target.step.kind
        return ReferenceFile(label, text, request, None, f"makes {kind}, not a video to cut from")
    source = status.sources.get(request)
    if source is None:
        return ReferenceFile(label, text, request, None, f"{request} has no fetched file")
    records = uploads()
    if records is None:
        return ReferenceFile(label, text, request, None, "the upload records cannot be read")
    upload = records.for_frame(source.sha256, form.seconds)
    if upload is None:
        named_frame = f"the frame at {seconds_text(form.seconds)} s of the fetched {request}"
        return ReferenceFile(label, text, request, None, f"no upload of {named_frame} is recorded")
    cut = next((row for row in reversed(records.prepared) if row.sha256 == upload.sha256), None)
    if cut is None:
        return ReferenceFile(
            label, text, request, None, "the records do not say where the uploaded frame lies"
        )
    path = Path(cut.path)
    if not path.is_file():
        return ReferenceFile(label, text, request, None, f"{named(path)} does not exist")
    return ReferenceFile(label, text, request, path)


def _is_plain_path(text: str) -> bool:
    return bool(text.strip()) and "://" not in text and not text.startswith("@")


def _named_picture(status: PlanStatus, label: str, text: str, name: str) -> ReferenceFile:
    """The latest fetched picture named `name` or `name-tN`: a plate no request of the plan made."""
    pattern = re.compile(re.escape(name) + r"(-t[1-9][0-9]*)?")
    held: list[Entry] = []
    for entry in _all_entries(status):
        if entry.state not in _FETCHED:
            continue
        stems = [Path(str(record.get("path"))).stem for record in entry.files]
        if any(pattern.fullmatch(stem) for stem in stems):
            held.append(entry)
    if not held:
        return ReferenceFile(label, text, None, None, "no request has that id")
    latest = max(held, key=lambda entry: (entry.started_at, entry.tool_use_id))
    LOG.info("%s names no request, so it is the picture of %s", text, latest.tool_use_id)
    return _picture_in(latest, label, text, name)


def _local_picture(
    status: PlanStatus, label: str, text: str, uploads: Callable[[], Records | None]
) -> ReferenceFile:
    try:
        form = read_form(text)
    except FormError as error:
        return ReferenceFile(label, text, None, None, str(error))
    if isinstance(form, FrameForm):
        return _cut_frame(status, label, form, uploads)
    if form is None and _is_plain_path(text):
        form = FileForm(text, text)
    if not isinstance(form, FileForm):
        return ReferenceFile(label, text, None, None, "is not a plain file")
    path = local_path(form, status.plan.folder)
    if path is None:
        return ReferenceFile(
            label, text, None, None, "its path is relative and the plan has no folder"
        )
    if not _is_picture(path):
        video = path if _is_video(path) and path.is_file() else None
        return ReferenceFile(
            label, text, None, path, f"{named(path)} is not a picture", video=video
        )
    if not path.is_file():
        return ReferenceFile(label, text, None, path, f"{named(path)} does not exist")
    return ReferenceFile(label, text, None, path)


def reference_files(
    status: PlanStatus,
    step: Step,
    sent: SentRequest | None = None,
    uploads: Callable[[], Records | None] | None = None,
) -> Sequence[ReferenceFile]:
    """The pictures in the request's input, in the order it names them, numbered R1, R2, ...
    An edit's chain root comes after them, so the judge can compare with where the chain started.

    For a take judged as sent, a picture of another request is the one whose link the call sent;
    `uploads` reads the records that say where a frame cut from a take lies.
    """
    sent_links = {} if sent is None else strings_in(sent.sent_input)
    where: dict[str, str] = {}
    for form in forms_in(step.input):
        where.setdefault(form.text, form.path)
    found: list[ReferenceFile] = []
    for place, text in enumerate(reference_texts(step, root_text(status.plan, step))):
        label = label_at(place)
        if text.startswith(REF_PREFIX):
            request, image = split_ref(text.removeprefix(REF_PREFIX))
            link = sent_links.get(where.get(text, ""))
            as_sent = None if link is None else _sent_picture(status, label, text, request, link)
            target = status.status_of(request)
            if as_sent is not None:
                found.append(as_sent)
            elif target is None:
                found.append(_named_picture(status, label, text, request))
            elif target.step.kind != "image":
                kind = target.step.kind
                found.append(
                    ReferenceFile(label, text, target.step.id, None, f"makes {kind}, not a picture")
                )
            else:
                found.append(_fetched_picture(target, label, text, image or 1))
        else:
            found.append(_local_picture(status, label, text, uploads or _no_uploads))
    return found
