"""The text dvr-deliver prints: the QC report of a file, of a platform file and of a folder."""

from __future__ import annotations

from dvrkit.deliver import Loudness, Report
from dvrkit.deliver_finish import NOISE_NOTE_GAIN_DB
from dvrkit.deliver_folder import DeliveredFile, FolderReport
from dvrkit.deliver_platform import Choice
from dvrkit.deliver_platform_model import Plan, PlatformReport, colour_changes
from dvrkit.sizes import GIB
from dvrkit.upload_notes import CoverNote
from dvrkit.verify_model import TAGS, Finding, show
from dvrkit.verify_ruling import bytes_text, range_text


def _loudness_line(loudness: Loudness) -> str:
    return f"{loudness.integrated:.1f} LUFS, true peak {loudness.true_peak:.1f} dBTP"


def _bitrate_text(size_bytes: int, seconds: float) -> str:
    # A file with no length has no bitrate, and the report must still get to say what failed.
    if seconds <= 0:
        return "unknown bitrate"
    return f"{size_bytes * 8 / seconds / 1e6:.1f} Mbps"


def _noise_note(gain_db: float) -> str:
    if gain_db <= NOISE_NOTE_GAIN_DB:
        return ""
    return "; the gain lifts the noise floor by as much, a louder mix is the cleaner remedy"


def format_report(report: Report) -> str:
    """The report as the lines the command prints: master, finish, delivered file, cover, QC."""
    master, delivered = report.master, report.delivered
    bitrate = _bitrate_text(report.size_bytes, delivered.duration)
    lines = [
        f"master    {master.width}x{master.height} {master.fps:.2f} fps {master.duration:.2f} s "
        f"{master.video_codec}, {_loudness_line(report.master_loudness)}",
        f"finish    {report.finish.gain_db:+.2f} dB gain, "
        f"limiter at {report.spec.limiter_ceiling_db:g} dBFS{_noise_note(report.finish.gain_db)}",
        f"delivered {delivered.width}x{delivered.height} {delivered.fps:.2f} fps "
        f"{delivered.duration:.2f} s {delivered.video_codec} + {delivered.audio_codec} "
        f"{delivered.sample_rate} Hz {delivered.channels} ch, "
        f"{bitrate}, {_loudness_line(report.delivered_loudness)}",
        f"cover     {report.cover}",
    ]
    if report.problems:
        lines += [f"PROBLEM   {problem}" for problem in report.problems]
    else:
        lines.append("QC        ok")
    return "\n".join(lines)


def _choice_line(choice: Choice) -> str:
    line = f"{choice.name} {show(choice.value)} from {choice.source.value}"
    return f"{line} [{', '.join(choice.evidence)}]" if choice.evidence else line


def _warning_line(warning: Finding) -> str:
    return f"{TAGS[warning.level]} {warning.code}: {warning.message}"


def _colour_line(plan: Plan) -> str:
    changes = colour_changes(plan.master.colour, plan.recipe.spec.colour)
    if not changes:
        return "colour    as the master's"
    note = plan.retag_note
    return f"colour    {', '.join(changes)} ({note}; not yet tested at the platform's ingest)"


def _plan_lines(plan: Plan, platform: str) -> list[str]:
    recipe, master, spec = plan.recipe, plan.master, plan.recipe.spec
    length = f"{master.duration:.2f} s"
    if recipe.duration is not None:
        length += f", {platform} takes {range_text(recipe.duration, ' s')}"
    size = f"about {bytes_text(plan.estimate_bytes)}"
    if recipe.byte_cap is not None:
        size += f", {platform} takes up to {bytes_text(recipe.byte_cap)}"
    return [
        f"plan      master {master.width}x{master.height} {master.fps:.2f} fps {length}",
        f"          video {spec.video.bitrate} + audio {spec.audio_bitrate}: {size}",
        f"          {bytes_text(plan.free_bytes)} free in {plan.folder}, "
        f"{plan.reserve_bytes / GIB:g} GiB kept free",
        *(f"recipe    {_choice_line(choice)}" for choice in recipe.choices),
        _colour_line(plan),
        *(_warning_line(warning) for warning in plan.warnings),
    ]


def _outcome_line(report: PlatformReport) -> str:
    if report.ok:
        return "outcome   ok"
    reasons = []
    if report.delivery.problems:
        reasons.append(f"{len(report.delivery.problems)} QC problem(s)")
    if report.failed_checks:
        reasons.append(f"failed check(s): {', '.join(report.failed_checks)}")
    return f"outcome   FAILED: {'; '.join(reasons)}; the files are kept"


def format_platform_report(report: PlatformReport) -> str:
    """The plan, the QC report of the delivery, the platform's gate and the outcome."""
    lines = [
        *_plan_lines(report.plan, report.request.platform),
        format_report(report.delivery),
        report.verdict.as_text(strict=False).rstrip("\n"),
        _outcome_line(report),
    ]
    return "\n".join(lines)


def format_folder_report(report: FolderReport) -> str:
    """The folder, then the report of each file under its platform's name."""
    lines = [f"folder    {report.folder}", f"notes     {report.notes}"]
    for each in report.files:
        lines.append(f"== {each.platform}")
        lines.append(file_text(each).rstrip("\n"))
        if each.cover is not None:
            lines.append(_cover_line(each.cover))
    lines.append(_folder_outcome(report))
    return "\n".join(lines)


def _cover_line(cover: CoverNote) -> str:
    parts = [cover.name]
    if (source := cover.second_text()) is not None:
        parts.append(source)
    if cover.grid is not None:
        parts.append(cover.grid)
    line = f"cover     {'; '.join(parts)}"
    return line if cover.trim is None else f"{line}\ntrim      {cover.trim}"


def _folder_outcome(report: FolderReport) -> str:
    if report.ok:
        return "outcome   ok"
    return "outcome   FAILED: see the files above; all are kept"


def file_text(delivered: DeliveredFile) -> str:
    report = delivered.report
    if isinstance(report, PlatformReport):
        return format_platform_report(report)
    return format_report(report)
