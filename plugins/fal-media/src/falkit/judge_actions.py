"""The three things `falkit judge` does: show a sheet, record an answer, add a fix."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, PROG
from falkit.config import MAX_DOWNLOAD_BYTES, SCAN_MAX_SECONDS
from falkit.face_frames import ColourFrame, FrameError, face_frames
from falkit.face_identity import shipped_identity_rules
from falkit.face_models import FaceModelError
from falkit.fetch_probe import probe_file
from falkit.fetch_process import ProcessRunner, ToolError, require_tools
from falkit.journal_store import JournalFactory
from falkit.judge_answer import Answer, QuestionAnswer, check_answer
from falkit.judge_colour import (
    ColourMeasureError,
    FaceColours,
    FacePicture,
    measure_edit,
    shipped_colour_check,
)
from falkit.judge_contact import ContactSheets, prepare_folder, render_contact
from falkit.judge_context import JudgeContext
from falkit.judge_cover import PixelBox
from falkit.judge_decision import Verdict, relip_verdict, verdict_for
from falkit.judge_edit import EDIT_ENDPOINT
from falkit.judge_figure_colour import with_figure_colour
from falkit.judge_files import JudgedFile, ReferenceFile, find_file, reference_files
from falkit.judge_fix import plan_fix, plan_user_fix
from falkit.judge_held_actions import held_checked, window_sheet
from falkit.judge_history import earlier_faults, earlier_tags
from falkit.judge_identity import IdentityGate, IdentityMiss, MasterPicture
from falkit.judge_layout import plan_layout
from falkit.judge_motion import TakeFacts
from falkit.judge_motion_file import read_motion, write_motion
from falkit.judge_pairs import joins_of
from falkit.judge_plan_file import read_plan_file, replace_plan_file
from falkit.judge_prefilter import CODES as PREFILTER_CODES
from falkit.judge_prefilter import (
    Prefilter,
    PrefilterVerdict,
    shipped_prefilter,
    skip_document,
    skip_lines,
    write_check,
)
from falkit.judge_raster import RasterError
from falkit.judge_record import (
    LipCheck,
    filed_questions,
    lip_check,
    record_path,
    require_matching_record,
    write_record,
)
from falkit.judge_reference_video import video_strips
from falkit.judge_render import SheetView, sheet_document, sheet_text
from falkit.judge_report import fix_text, record_text
from falkit.judge_scan_render import scan_document, scan_text
from falkit.judge_sent import SentRequest, as_sent
from falkit.judge_sheet import (
    COLOUR_KEY,
    ColourLoss,
    Sheet,
    build_sheet,
    colour_loss,
    person_references,
    prompt_of,
)
from falkit.judge_skin import ReferenceColour, ReferenceColours
from falkit.judge_take_colour import TakeColour
from falkit.judge_take_scan import TakeScan, scan_take
from falkit.ledger_cli_write import Refusal
from falkit.lip_offset import shipped_lip_sync
from falkit.media_files import sha256_of
from falkit.media_kinds import PICTURE, VIDEO
from falkit.media_look import look_at, named
from falkit.metrics_file import MetricsFileError
from falkit.ml_packages import MissingPackageError
from falkit.ml_weights import WeightsError
from falkit.motion_thresholds import shipped_thresholds
from falkit.plan_checks import PlanChecker
from falkit.plan_input import REF_PREFIX, forms_in
from falkit.plan_loader import parse_plan
from falkit.plan_media import MediaChecker
from falkit.plan_model import Plan, Step
from falkit.prefilter_measure import PrefilterError
from falkit.qc_record import file_qc
from falkit.report_json import to_json
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.trim_window import measured_window, proposed_line

LOG = logging.getLogger(__name__)

_FFMPEG_TOOLS = ("ffmpeg", "ffprobe")
# Every note on why an edit's colour went unmeasured opens so; a reference's record is read by it.
_UNMEASURED = "colour not measured"


@dataclass(frozen=True)
class FileChoice:
    """Which file is judged: a try of the ledger, a file by path, else the chosen take."""

    attempt: int | None = None
    file: Path | None = None


@dataclass(frozen=True)
class SheetOptions:
    which: FileChoice
    frames_folder: Path | None
    as_json: bool
    # The answer whose held track the window sheet follows; None for the take's own sheet.
    held_from: Path | None = None


@dataclass(frozen=True)
class FixOptions:
    answer: Path | None
    which: FileChoice = FileChoice()
    # The user's own edit: no answer is read, and this sentence is the repair.
    sentence: str | None = None
    by: str | None = None
    # Failed questions of the answer whose fix sentences stay out of the prompt.
    drop: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if (self.by == "user") == (self.answer is not None):
            raise ValueError("a fix takes either an answer or the user's edit, not both")
        if (self.sentence is not None) != (self.by == "user"):
            raise Refusal("--sentence goes with --by user, and a fix by the user needs it")
        if self.drop and self.by == "user":
            raise Refusal("--drop leaves out questions of an answer; a fix by the user has none")


@dataclass(frozen=True)
class ScanOptions:
    file: Path
    as_json: bool


@dataclass(frozen=True)
class RecordOptions:
    which: FileChoice
    answer: Path
    journal: JournalFactory
    # The reason for filing a second record of the file; None for a first one.
    supersede: str | None = None
    # Who said yes to the relip offered for the take; None where no yes is filed.
    relip_by: str | None = None
    # The judge's answer to the held props' window sheet, where the held track asks one.
    window_answer: Path | None = None


def file_of(ctx: JudgeContext, which: FileChoice) -> JudgedFile:
    runner = ctx.sources.runner()
    return find_file(
        ctx.status, ctx.step.id, runner, which.attempt, which.file, ctx.calls, ctx.uploads
    )


def acted_file(ctx: JudgeContext, which: FileChoice) -> JudgedFile:
    """The file an answer is acted on: the one `record` filed it for, unchanged since."""
    judged = file_of(ctx, which)
    require_matching_record(judged)
    return judged


def _read_answer(path: Path) -> object:
    try:
        return read_json_file(path, "the judge's answer", fenced=True)
    except StrictJsonError as error:
        raise Refusal(f"the answer is refused: {error}") from error


def checked_answer(ctx: JudgeContext, judged: JudgedFile, answer_path: Path) -> Answer:
    """A fault that acts needs a sentence for a still (its edit) and for a take (its redraw).
    The colour inside the boxes the judge drew is measured here, so every action sees it."""
    sheet = recorded_sheet(ctx, judged)
    answer = check_answer(
        sheet,
        _read_answer(answer_path),
        fixable=True,
        filed=filed_questions(judged.path, judged.sha256),
    )
    return with_figure_colour(ctx, judged, answer)


def _require_short(name: str, length: float | None) -> None:
    """A take is scanned frame by frame, so a file that is not a take's length is left alone."""
    if length is not None and length > SCAN_MAX_SECONDS:
        raise Refusal(
            f"{name} lasts {length:.0f} s; a take is scanned up to {SCAN_MAX_SECONDS:.0f} s"
        )


def _facts(plan: Plan, step: Step, scan: TakeScan) -> TakeFacts:
    """The take's scan and pictures, with a large frame where each of its windows ends."""
    ends = {join.id: join.at_s for join in joins_of(plan, step) if join.side == "before"}
    return TakeFacts(scan, plan_layout(scan, ends))


def _prefiltered(ctx: JudgeContext, judged: JudgedFile) -> tuple[PrefilterVerdict | None, str]:
    """The prefilter's verdict on a take, its fails kept beside it; one that cannot run lets the
    judge look, since only a measured fail skips the judge."""
    rules = shipped_prefilter()
    try:
        verdict = Prefilter(ctx.sources.runner(), rules).verdict(ctx.status, ctx.step, judged)
    except (PrefilterError, MetricsFileError) as error:
        LOG.warning("the prefilter of %s did not run: %s", judged.path.name, error)
        return None, f"the prefilter did not run, so the judge looks: {error}"
    write_check(judged.path, judged.sha256, verdict, rules)
    return verdict, ""


CLEARED = "the user's pass cleared the prefilter's fail, so the judge looks"


def _cleared(ctx: JudgeContext, judged: JudgedFile) -> bool:
    """No fail of the prefilter holds the take any longer: the user passed it after it was found."""
    found = file_qc(judged.path, judged.sha256, ctx.calls.rows).records
    return not any(record.code in PREFILTER_CODES and record.holds for record in found)


def with_prefilter(sheet: Sheet, verdict: PrefilterVerdict | None, note: str = "") -> Sheet:
    """The sheet with the prefilter's lines among its notes, measured values the judge may read."""
    lines = [*verdict.lines(), note] if verdict is not None else [note]
    return replace(sheet, notes=(*sheet.notes, *(line for line in lines if line)))


def _drawn_take(
    ctx: JudgeContext, judged: JudgedFile, folder: Path | None
) -> tuple[TakeFacts, ContactSheets]:
    """Scans the take, keeps the scan beside it, and draws its contact sheets into a new folder."""
    runner = ctx.sources.runner()
    scan = scan_take(judged.path, runner, shipped_thresholds())
    facts = _facts(ctx.plan, ctx.step, scan)
    write_motion(judged.path, judged.sha256, scan)
    _kept_window(ctx.step, judged, runner, scan)
    sheets = render_contact(judged.path, facts.layout, prepare_folder(folder), runner)
    return facts, sheets


def _kept_window(step: Step, judged: JudgedFile, runner: ProcessRunner, scan: TakeScan) -> None:
    """The window of the take is measured beside its scan; it is display and a proposal, so a
    failure to measure it never stops the sheet."""
    try:
        measured_window(step, judged, runner, scan)
    except (RasterError, MetricsFileError) as error:
        LOG.warning("the window of %s is not measured: %s", judged.path.name, error)


def _with_window(sheet: Sheet, judged: JudgedFile) -> Sheet:
    """The sheet with the window proposed for the take among its notes: the trim is the default."""
    if judged.kind != VIDEO:
        return sheet
    try:
        line = proposed_line(judged.path, judged.sha256)
    except MetricsFileError as error:
        LOG.warning("the window of %s cannot be read back: %s", judged.path.name, error)
        return sheet
    return sheet if line is None else replace(sheet, notes=(*sheet.notes, line))


def _colour_sources(
    ctx: JudgeContext, step: Step, sent: SentRequest | None
) -> list[ReferenceFile] | None:
    """The pictures an edit's colour is measured against; None where its colour is not measured."""
    if step.kind != "image":
        return None
    # Only the palette the brief chose skips it: colour words in a style line are what bleach.
    if step.shows is not None and step.shows.palette == "monochrome":
        LOG.info("%s shows a monochrome palette, so its colour is not measured", step.id)
        return None
    given = {form.text for form in forms_in(step.input)}
    repaired = None if step.fixes is None else f"{REF_PREFIX}{step.fixes}"
    return [
        ref
        for ref in reference_files(ctx.status, step, sent, ctx.uploads)
        if ref.source in given and ref.source != repaired
    ]


def _on_plain_ground(step: Step) -> bool:
    """A plate of a person, a look or a prop: its request shows people or props and no place."""
    shows = step.shows
    if shows is None or shows.place is not None or shows.light is not None:
        return False
    return bool(shows.people) or bool(shows.props)


def _colour(
    ctx: JudgeContext, step: Step, judged: JudgedFile
) -> tuple[ColourLoss | None, str | None]:
    """An edit's colour against the one picture it was made from, or why it is not measured."""
    if judged.kind != PICTURE:
        return None, None
    sources = _colour_sources(ctx, step, judged.sent)
    if not sources:
        return None, None
    # A face picture is measured inside the face: its edit may put the person on another ground.
    if len(sources) > 1 or _face_pictures(ctx, step, sources, []):
        return _face_colour(ctx, step, judged, sources)
    source = sources[0]
    if source.path is None or source.problem is not None:
        return None, f"{_UNMEASURED}: {source.label} cannot be opened"
    try:
        kept = measure_edit(
            judged.path,
            source.path,
            ctx.sources.runner(),
            shipped_colour_check(),
            plain_ground=_on_plain_ground(step),
        )
    except (ColourMeasureError, ToolError) as error:
        LOG.warning("the colour of %s is not measured: %s", judged.path.name, error)
        return None, f"{_UNMEASURED}: {error}"
    if kept is None:
        return None, f"{_UNMEASURED}: {source.label} has too little colour to compare with"
    return (colour_loss(source.label, kept, step) if kept.lost else None), None


def _face_pictures(
    ctx: JudgeContext, step: Step, sources: list[ReferenceFile], notes: list[str]
) -> dict[str, list[FacePicture]]:
    """For each person shown, the pictures among the sources that are face pictures of them."""
    shown = () if step.shows is None or step.shows.people is None else step.shows.people
    labels = person_references(ctx.plan, step)
    usable = {ref.label: ref.path for ref in sources if ref.path is not None and not ref.problem}
    found: dict[str, list[FacePicture]] = {}
    missing: list[str] = []
    for person in shown:
        listed = labels.get(person.name.strip().casefold(), ())
        pictures = [FacePicture(label, usable[label]) for label in listed if label in usable]
        if pictures:
            found[person.name] = pictures
        else:
            missing.append(person.name)
    if found:
        notes += [f"none of them is a face picture of {name}" for name in missing]
    return found


def _face_colour(
    ctx: JudgeContext, step: Step, judged: JudgedFile, sources: list[ReferenceFile]
) -> tuple[ColourLoss | None, str | None]:
    """An edit of several pictures: each face against the face pictures of that person among them.

    A share of the whole picture holds for one source only.
    """
    labels = ", ".join(ref.label for ref in sources)
    made = (
        f"the picture is made from {labels}"
        if len(sources) == 1
        else f"the picture is made from {len(sources)} pictures ({labels})"
    )
    notes: list[str] = []
    people = _face_pictures(ctx, step, sources, notes)
    if not people:
        return (
            None,
            f"{_UNMEASURED}: {made}, and none of them is a face picture of a person it shows",
        )
    try:
        faces = FaceColours(
            ctx.sources.faces(),
            shipped_identity_rules(),
            ctx.sources.runner(),
            shipped_colour_check(),
        )
        found, missed = faces.kept(judged.path, people)
    except (
        MissingPackageError,
        WeightsError,
        FaceModelError,
        FrameError,
        ColourMeasureError,
        ToolError,
    ) as error:
        LOG.warning("the faces of %s are not measured: %s", judged.path.name, error)
        return None, f"{_UNMEASURED}: {made}, and its faces could not be read: {error}"
    lost = [each for each in found if each.kept.lost]
    worst = min(lost, key=lambda each: each.kept.share, default=None)
    loss = None if worst is None else ColourLoss(worst.label, worst.kept, face=worst.person)
    notes += missed
    return loss, (f"{_UNMEASURED} for every face: {made}; {'; '.join(notes)}" if notes else None)


def _first_frame(path: Path, runner: ProcessRunner) -> ColourFrame | None:
    frames = face_frames(path, runner)
    try:
        return next(frames, None)
    finally:
        frames.close()


def _measured_colour(ctx: JudgeContext, step: Step, judged: JudgedFile) -> list[str]:
    """What a take lost of its colour, from its frames, as lines for the notes; a measure that
    cannot run says so, since a silent one would read as a colour that held."""
    if step.shows is not None and step.shows.palette == "monochrome":
        return []
    runner = ctx.sources.runner()
    sources = list(reference_files(ctx.status, step, judged.sent, ctx.uploads))
    people = _face_pictures(ctx, step, sources, [])
    try:
        pictures = {
            name: [
                (each.label, frame) for each in faces if (frame := _first_frame(each.path, runner))
            ]
            for name, faces in people.items()
        }
        models = ctx.sources.faces() if pictures else None
        measure = TakeColour(models, shipped_identity_rules(), shipped_colour_check())
        return measure.lines(face_frames(judged.path, runner), pictures)
    except (MissingPackageError, WeightsError, FaceModelError, FrameError, ToolError) as error:
        LOG.warning("the colour of %s is not measured: %s", judged.path.name, error)
        return [f"{_UNMEASURED}: the take's frames could not be read: {error}"]


def _with_measures(sheet: Sheet, lines: list[str]) -> Sheet:
    return replace(sheet, notes=(*sheet.notes, *lines))


def _identity(
    ctx: JudgeContext, step: Step, judged: JudgedFile
) -> tuple[list[IdentityMiss], str | None]:
    """The faces of a picture against the identity master of each person who has one."""
    if judged.kind != PICTURE or step.shows is None or not step.shows.people:
        return [], None
    labels = person_references(ctx.plan, step)
    files = {
        ref.label: ref
        for ref in reference_files(ctx.status, step, judged.sent, ctx.uploads)
        if ref.path is not None and ref.problem is None
    }
    masters: list[MasterPicture] = []
    notes: list[str] = []
    for person in step.shows.people:
        if person.identity is None or not person.face_seen:
            continue
        label = labels[person.name.strip().casefold()][0]
        path = files.get(label)
        if path is not None and path.path is not None:
            masters.append(MasterPicture(person.name, label, path.path))
        else:
            notes.append(
                f"identity not measured: {label}, the master of {person.name}, cannot be opened"
            )
    if not masters:
        return [], "; ".join(notes) or None
    try:
        gate = IdentityGate(ctx.sources.faces(), shipped_identity_rules(), ctx.sources.runner())
        misses, unread = gate.misses(judged.path, masters)
    except (MissingPackageError, WeightsError, FaceModelError, FrameError, ToolError) as error:
        LOG.warning("the identity of %s is not measured: %s", judged.path.name, error)
        return [], f"identity not measured: its faces could not be read: {error}"
    notes += unread
    return misses, "; ".join(notes) or None


def _colour_on_record(picture: Path) -> ReferenceColour:
    """What the record beside a picture says of its colour; without a usable one, not measured."""
    path = record_path(picture)
    if not path.is_file():
        return "unmeasured"
    try:
        document = read_json_file(path, "the record")
    except StrictJsonError as error:
        LOG.warning("%s cannot be read, so its colour counts as not measured: %s", path, error)
        return "unmeasured"
    if not isinstance(document, dict) or document.get("sha256") != sha256_of(picture)[0]:
        LOG.info("%s is not the record of these bytes, so its colour counts as not measured", path)
        return "unmeasured"
    questions, notes = document.get("questions"), document.get("notes")
    if isinstance(questions, list) and any(
        isinstance(each, dict) and each.get("key") == COLOUR_KEY for each in questions
    ):
        return "lost"
    if isinstance(notes, list) and any(str(note).startswith(_UNMEASURED) for note in notes):
        return "unmeasured"
    return "kept"


def _own_colour(ctx: JudgeContext, reference: ReferenceFile) -> ReferenceColour:
    """A picture's colour is measured only when it is an edit of other pictures and was judged."""
    made_by = None if reference.request is None else ctx.plan.step(reference.request)
    if made_by is None or reference.path is None or reference.problem is not None:
        return "unmeasured"
    if not _colour_sources(ctx, made_by, None):
        return "unmeasured"
    return _colour_on_record(reference.path)


def _reference_colours(ctx: JudgeContext, step: Step, judged: JudgedFile) -> ReferenceColours:
    """What judging each reference of a still found of its own colour, for its skin question."""
    references = reference_files(ctx.status, step, judged.sent, ctx.uploads)
    return ReferenceColours.of({each.label: _own_colour(ctx, each) for each in references})


def sheet_for(ctx: JudgeContext, judged: JudgedFile, take: TakeFacts | None = None) -> Sheet:
    """The file's sheet, built for the request as its call sent it when the plan has moved on."""
    step = as_sent(ctx.step, judged.sent)
    loss, note = _colour(ctx, step, judged)
    colours = _reference_colours(ctx, step, judged) if step.kind == "image" else None
    misses, identity_note = _identity(ctx, step, judged)
    sheet = build_sheet(
        ctx.plan,
        step,
        take=take,
        colour=loss,
        reference_colours=colours,
        identity=misses,
        earlier_faults=earlier_faults(ctx.status, step),
    )
    notes = [*sheet.notes, *(each for each in (note, identity_note) if each is not None)]
    if judged.sent is not None:
        notes.append(judged.sent.note)
    return replace(sheet, notes=tuple(notes))


def recorded_sheet(ctx: JudgeContext, judged: JudgedFile) -> Sheet:
    """The sheet an answer is checked against: for a take, the one its kept scan makes."""
    if judged.kind != "video":
        return sheet_for(ctx, judged)
    scan = read_motion(judged.path, judged.sha256)
    return sheet_for(ctx, judged, _facts(ctx.plan, ctx.step, scan))


@dataclass(frozen=True)
class PrintedSheet:
    text: str
    # The prefilter's verdict where its fail holds the take, so no judge is asked.
    skipped: PrefilterVerdict | None = None


def run_sheet(ctx: JudgeContext, options: SheetOptions, out: TextIO, err: TextIO) -> int:
    if options.held_from is None:
        out.write(print_sheet(ctx, options, err).text)
        return EXIT_OK
    if options.as_json:
        raise Refusal("the window sheet of --held-from is printed as text only; leave --json out")
    judged = file_of(ctx, options.which)
    answer = checked_answer(ctx, judged, options.held_from)
    runner = ctx.sources.runner()
    require_tools(runner, _FFMPEG_TOOLS)
    out.write(window_sheet(judged.path, answer, options.frames_folder, runner))
    return EXIT_OK


def _window_command(ctx: JudgeContext, options: RecordOptions) -> str:
    which = options.which
    chosen = (
        f" --attempt {which.attempt}"
        if which.attempt is not None
        else (f" --file {which.file}" if which.file is not None else "")
    )
    return (
        f"{PROG} judge sheet {ctx.path} --step {ctx.step.id}{chosen} --held-from {options.answer}"
    )


def print_sheet(ctx: JudgeContext, options: SheetOptions, err: TextIO) -> PrintedSheet:
    """The sheet of the file, or the prefilter's skip where its fail still holds the take."""
    judged = file_of(ctx, options.which)
    facts, sheets, verdict, note = None, None, None, ""
    if judged.kind == "video":
        require_tools(ctx.sources.runner(), _FFMPEG_TOOLS)
        _require_short(judged.path.name, judged.duration_s)
        # A still may be plain by design, a backdrop or a card; a black or flat take never is.
        verdict, note = _prefiltered(ctx, judged)
        if verdict is not None and not verdict.passed:
            if not _cleared(ctx, judged):
                return PrintedSheet(_skipped(ctx, judged, verdict, options.as_json), verdict)
            LOG.info("%s: the user cleared the prefilter's fail, so the judge looks", ctx.step.id)
            note = CLEARED
        facts, sheets = _drawn_take(ctx, judged, options.frames_folder)
    elif options.frames_folder is not None:
        err.write(f"{PROG}: note: --frames is for takes; the picture is given as it is\n")
    step = as_sent(ctx.step, judged.sent)
    sheet = _with_window(with_prefilter(sheet_for(ctx, judged, facts), verdict, note), judged)
    if judged.kind == VIDEO:
        sheet = _with_measures(sheet, _measured_colour(ctx, step, judged))
    view = SheetView(
        ctx.plan.plan_id,
        step,
        judged,
        sheet,
        prompt_of(step),
        _shown_references(ctx, step, judged, sheets),
        sheets,
    )
    return PrintedSheet(to_json(sheet_document(view)) if options.as_json else sheet_text(view))


def _shown_references(
    ctx: JudgeContext, step: Step, judged: JudgedFile, sheets: ContactSheets | None
) -> Sequence[ReferenceFile]:
    """The references of the request; a video among them is drawn beside the take's pictures."""
    found = reference_files(ctx.status, step, judged.sent, ctx.uploads)
    if sheets is None:
        return found
    return video_strips(found, sheets.folder, ctx.sources.runner())


def _skipped(
    ctx: JudgeContext, judged: JudgedFile, verdict: PrefilterVerdict, as_json: bool
) -> str:
    LOG.info("%s of %s fails the prefilter, so no judge is asked", judged.path.name, ctx.step.id)
    if as_json:
        return to_json(skip_document(ctx.plan.plan_id, ctx.step.id, judged, verdict))
    return "\n".join(skip_lines(ctx.step.id, judged, verdict)) + "\n"


_NOT_THE_PERSON = (
    "only the person says yes to a relip: it spends money on an UNTESTED measure, so ask them, "
    "and on their yes run it again with --by user"
)


def _relipped(verdict: Verdict, lip: LipCheck, by: str) -> Verdict:
    """The relip the person said yes to; refused where none can be had or the yes is not theirs.
    Where no offset could be read or it cannot tell, their word alone files it, as a fix does."""
    offered, notes = lip.offered, lip.notes
    if offered is None and verdict.decision == "pass" and lip.unchecked is not None:
        if by != "user":
            raise Refusal(_NOT_THE_PERSON)
        LOG.info("a relip is filed on the person's yes, with no offset outside the bands")
        return Verdict(
            "relip",
            "the person said yes to a relip, with no lip offset read outside the bands, so the "
            "take's lips are synced again to its voice",
        )
    if offered is None:
        why = (
            notes[-1]
            if notes
            else (
                f"the decision is {verdict.decision}"
                if verdict.decision != "pass"
                else "no readable lip offset outside the bands is kept beside it "
                "(`falkit measure sound` keeps one)"
            )
        )
        raise Refusal(f"no relip is offered for this take: {why}")
    relipped = relip_verdict(offered.offer, by)
    if relipped is None:
        raise Refusal(_NOT_THE_PERSON)
    return relipped


def run_record(ctx: JudgeContext, options: RecordOptions, out: TextIO, err: TextIO) -> int:
    judged = file_of(ctx, options.which)
    window = None if options.window_answer is None else _read_answer(options.window_answer)
    answer = held_checked(
        checked_answer(ctx, judged, options.answer), window, _window_command(ctx, options)
    )
    verdict = verdict_for(answer, ctx.status, ctx.redraw_limit, earlier_tags(ctx.status, ctx.step))
    models = ctx.sources.models()
    lip = lip_check(judged, verdict, ctx.step, models, shipped_lip_sync())
    if options.relip_by is not None:
        verdict = _relipped(verdict, lip, options.relip_by)
    written = write_record(
        answer,
        judged,
        verdict,
        options.journal,
        options.supersede,
        lip=lip,
        subject_box=_pixel_box(ctx, answer, judged),
    )
    if written.journal_fault is not None:
        err.write(f"{PROG}: note: the record is written, but the journal did not take it\n")
    paths = (ctx.path, ctx.step.id, options.answer)
    out.write(record_text(answer, verdict, judged, written, paths, lip))
    return EXIT_OK


def _pixel_box(ctx: JudgeContext, answer: Answer, judged: JudgedFile) -> PixelBox | None:
    """The cover's subject box in pixels of the file, read from the picture's own size."""
    if answer.subject_box is None:
        return None
    size = probe_file(judged.path, ctx.sources.runner())
    if size.width is None or size.height is None:
        raise Refusal(f"{judged.path.name} has no picture size, so the subject box has no pixels")
    return answer.subject_box.in_pixels(size.width, size.height)


def without_findings(answer: Answer, dropped: frozenset[str]) -> Answer:
    """The answer without the named failed questions, so their sentences are not sent; the
    decision is made on the whole answer before this."""
    if not dropped:
        return answer

    def named(entry: QuestionAnswer) -> bool:
        return entry.question.id in dropped or entry.question.key in dropped

    acting = answer.acting
    known = {name for entry in acting for name in (entry.question.id, entry.question.key)}
    unknown = sorted(dropped - known)
    if unknown:
        failed = ", ".join(f"{e.question.id} ({e.question.key})" for e in acting) or "nothing"
        raise Refusal(
            f"--drop names {', '.join(unknown)}, which the answer did not fail; it failed {failed}"
        )
    if all(named(entry) for entry in acting):
        raise Refusal("--drop leaves no fault to repair; flag the picture or keep it instead")
    LOG.info("left out of the prompt by the person: %s", ", ".join(sorted(dropped)))
    return replace(answer, entries=tuple(e for e in answer.entries if not (e.acts and named(e))))


def _require_fix(verdict: Verdict) -> None:
    if verdict.decision != "fix":
        raise Refusal(f"nothing is fixed: the decision is {verdict.decision} ({verdict.why})")


def recheck_plan(ctx: JudgeContext, document: dict[str, object], what: str) -> Plan:
    """The edited plan must check as clean as the plan was: nothing is written otherwise."""
    old = ctx.inspected.review
    if old.problems:
        raise Refusal(
            f"the plan {ctx.path} has {len(old.problems)} problem(s) that stop it, so a {what} "
            "cannot be checked against it; `falkit plan check` lists them"
        )
    parsed = parse_plan(document)
    if parsed.plan is None:
        raise Refusal(f"the {what} would break the plan: {'; '.join(parsed.problems[:3])}")
    models = ctx.sources.models()
    checker = PlanChecker(
        models,
        ctx.inspected.estimator,
        ctx.inspected.schemas,
        MediaChecker(models, ctx.sources.runner()),
    )
    edited = replace(parsed.plan, folder=ctx.plan.folder)
    review = checker.review(edited)
    if review.problems:
        LOG.warning("the plan with the %s has %d problem(s)", what, len(review.problems))
        raise Refusal(f"the {what} would break the plan: {'; '.join(review.problems[:3])}")
    return edited


def run_fix(ctx: JudgeContext, options: FixOptions, out: TextIO) -> int:
    if ctx.step.kind != "image":
        raise Refusal(
            f"{ctx.step.id} makes a take, and a take is never edited: fix is for stills; "
            "a take with a critical fault is drawn again with `judge redraw`"
        )
    original = read_plan_file(ctx.path)
    schemas = ctx.inspected.schemas
    if options.by == "user":
        LOG.info("%s: the user asked for an edit, made from their sentence", ctx.step.id)
        sentence = options.sentence or ""
        edit = plan_user_fix(original.document, ctx.status, ctx.step, sentence, schemas)
    else:
        assert options.answer is not None
        answer = checked_answer(ctx, acted_file(ctx, options.which), options.answer)
        _require_fix(verdict_for(answer, ctx.status, ctx.redraw_limit))
        edit = plan_fix(
            original.document, ctx.status, without_findings(answer, options.drop), schemas
        )
    recheck_plan(ctx, edit.document, "fix")
    estimate = ctx.inspected.estimator.estimate(EDIT_ENDPOINT, edit.fields)
    layout = replace_plan_file(original, edit.document)
    out.write(fix_text(edit, estimate, ctx.path, layout, original.layout))
    return EXIT_OK


def run_scan(runner: ProcessRunner, options: ScanOptions, out: TextIO) -> int:
    """Measures every frame of a video file; what it finds is told, and nothing is written."""
    require_tools(runner, _FFMPEG_TOOLS)
    look = look_at(options.file, MAX_DOWNLOAD_BYTES, runner)
    if look.kind != VIDEO or look.found is None:
        raise Refusal(look.problem or f"{named(options.file)} is a {look.kind}, not a video")
    _require_short(named(options.file), look.found.probe.duration_s)
    scan = scan_take(options.file, runner, shipped_thresholds())
    LOG.info("scanned %s: %d event(s)", options.file.name, len(scan.events))
    if options.as_json:
        out.write(to_json(scan_document(options.file, scan)))
    else:
        out.write(scan_text(options.file, scan))
    return EXIT_OK
