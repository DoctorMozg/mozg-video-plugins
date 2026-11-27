"""How `dvr-render` shows a plan, a run, the status and a review copy: a page and JSON.

Words that came from Resolve or from a file are cut and folded on a page; the JSON keeps them."""

from __future__ import annotations

from collections.abc import Iterable
from fractions import Fraction

from dvrkit.backup_gate import describe_age
from dvrkit.probe_rules import QcFinding
from dvrkit.render_facts import BASIS, describe_facts, describe_size, facts_as_dict, shown
from dvrkit.render_plan import RenderPlan
from dvrkit.render_reader import JobView
from dvrkit.render_review import ReviewOutcome
from dvrkit.render_run import RunOutcome
from dvrkit.render_status import FileView, StatusView
from dvrkit.report import clipped

PATH_LIMIT = 200
MASTER_TEXT = "ProRes 422 HQ in a QuickTime .mov, 24-bit PCM sound at 48 kHz"
SOUND_TEXT = "24-bit PCM, 48 kHz"
# What a run does to the open project, said before it does it: none of it can be taken back.
RUN_CHANGES = (
    "make the timeline the open one",
    "set the render format and settings of the project, which persist there",
    "queue and start one render job",
    "leave Resolve on the Deliver page unless it was on Edit or Color, which it returns to",
)
_TAGS = {"fail": "[FAIL]", "warn": "[warn]"}


def _finding_lines(findings: Iterable[QcFinding]) -> list[str]:
    return [f"{_TAGS[finding.level]} {finding.code}: {finding.message}" for finding in findings]


def _bytes_text(count: int) -> str:
    return f"{count} bytes ({describe_size(count)})"


def _count(findings: tuple[QcFinding, ...]) -> str:
    fails = sum(finding.level == "fail" for finding in findings)
    return f"{fails} fail, {len(findings) - fails} warn"


def _findings_payload(findings: tuple[QcFinding, ...]) -> list[dict[str, str]]:
    return [finding.as_dict() for finding in findings]


def _timeline_line(plan: RenderPlan) -> str:
    timeline = plan.timeline
    return (
        f"timeline: {clipped(timeline.name)}: {timeline.width}x{timeline.height} at "
        f"{timeline.rate:g} fps, {timeline.frames} frames ({float(timeline.seconds):.3f} s), "
        f"{timeline.video_items} video clip(s)"
    )


def _range_lines(plan: RenderPlan) -> list[str]:
    window = plan.frame_range
    if window is None:
        return []
    seconds = float(Fraction(window.frames) / plan.timeline.exact_rate)
    return [
        f"range: frames {window.first} to {window.end} ({window.frames} frames, {seconds:.3f} s)"
    ]


def _space_line(plan: RenderPlan) -> str:
    keep = describe_size(plan.min_free_bytes)
    if plan.free_bytes is None:
        return f"free space: not known ({keep} must stay free)"
    return f"free space: {describe_size(plan.free_bytes)} ({keep} must stay free)"


def _backup_line(plan: RenderPlan) -> str:
    newest = plan.backup.newest
    if newest is None:
        return "backup: none found"
    age, limit = describe_age(newest.age), describe_age(plan.backup_max_age)
    return f"backup: {clipped(newest.path.name)}, {age} old (limit {limit})"


def _plan_head(plan: RenderPlan) -> list[str]:
    return [
        f"project: {clipped(plan.project)}",
        _timeline_line(plan),
        *_range_lines(plan),
        f"master: {MASTER_TEXT}",
        f"target: {clipped(str(plan.target), PATH_LIMIT)}",
        f"report: {clipped(str(plan.report), PATH_LIMIT)}",
        f"size: about {describe_size(plan.estimate.total_bytes)} ({BASIS})",
        _space_line(plan),
        _backup_line(plan),
    ]


def _plan_core(plan: RenderPlan) -> dict[str, object]:
    newest = plan.backup.newest
    return {
        "project": plan.project,
        "timeline": plan.timeline.as_dict(),
        "range": None
        if plan.frame_range is None
        else {
            "first": plan.frame_range.first,
            "end": plan.frame_range.end,
            "frames": plan.frame_range.frames,
        },
        "master": {
            "format": plan.spec.format,
            "codec": plan.spec.codec,
            "extension": plan.spec.extension,
            "sound": SOUND_TEXT,
        },
        "folder": str(plan.directory),
        "name": plan.name,
        "target": str(plan.target),
        "report": str(plan.report),
        "disk": {
            **plan.estimate.as_dict(),
            "free_bytes": plan.free_bytes,
            "min_free_bytes": plan.min_free_bytes,
        },
        "backup": {
            "fresh": plan.backup.fresh,
            "newest": None if newest is None else str(newest.path),
            "age_seconds": None if newest is None else round(newest.age, 3),
            "max_age_seconds": plan.backup_max_age,
        },
    }


def plan_lines(plan: RenderPlan) -> list[str]:
    return [
        *_plan_head(plan),
        f"run would: {'; '.join(RUN_CHANGES)}",
        *_finding_lines(plan.findings),
        f"plan: {_count(plan.findings)}",
    ]


def plan_payload(plan: RenderPlan) -> dict[str, object]:
    return {
        **_plan_core(plan),
        "run_changes": list(RUN_CHANGES),
        "findings": _findings_payload(plan.findings),
        "ok": not plan.failed,
    }


def _job_line(outcome: RunOutcome) -> str:
    if outcome.job is None:
        return "job: none found in the render queue"
    record, status = outcome.job["record"], outcome.job["status"]
    words = [f"status {shown(status['JobStatus'])}" if "JobStatus" in status else "no status"]
    percent = status.get("CompletionPercentage")
    if isinstance(percent, int | float) and not isinstance(percent, bool):
        words.append(f"{percent:g}%")
    return f"job: {clipped(str(record.get('JobId')), 60)}, {', '.join(words)}"


def outcome_lines(outcome: RunOutcome, report_written: bool) -> list[str]:
    plan = outcome.plan
    lines = [
        f"project: {clipped(plan.project)}",
        _timeline_line(plan),
        f"target: {clipped(str(plan.target), PATH_LIMIT)}",
        f"rendered: {'yes' if outcome.rendered else 'no'}",
        _job_line(outcome),
    ]
    if outcome.size is not None:
        lines.append(f"file: {_bytes_text(outcome.size)}")
    if outcome.facts is not None:
        lines.append(f"master: {describe_facts(outcome.facts)}")
    lines += _finding_lines(outcome.findings)
    if report_written:
        lines.append(f"report: {clipped(str(plan.report), PATH_LIMIT)}")
    lines.append(f"run: {'failed' if outcome.failed else 'done'} ({_count(outcome.findings)})")
    return lines


def outcome_payload(outcome: RunOutcome) -> dict[str, object]:
    return {
        **_plan_core(outcome.plan),
        "rendered": outcome.rendered,
        "job": None
        if outcome.job is None
        else {key: dict(part) for key, part in outcome.job.items()},
        "file": None
        if outcome.size is None
        else {
            "bytes": outcome.size,
            "facts": None if outcome.facts is None else facts_as_dict(outcome.facts),
        },
        "findings": _findings_payload(outcome.findings),
        "ok": not outcome.failed,
    }


def _percent(job: JobView) -> str:
    return "no percentage" if job.percent is None else f"{job.percent:g}%"


def _queue_lines(view: StatusView) -> list[str]:
    queue = view.queue
    if queue is None:
        return []
    jobs = queue.jobs
    lines = [
        f"project: {clipped(queue.project)}",
        f"rendering: {'yes' if queue.rendering else 'no'}",
    ]
    if not jobs.total:
        return [*lines, "queue: empty"]
    hidden = jobs.total - len(jobs.jobs)
    older = f", the newest {len(jobs.jobs)} shown" if hidden else ""
    lines.append(f"queue: {jobs.total} job(s){older}")
    for job in jobs.jobs:
        error = f", error {shown(job.error)}" if job.error else ""
        lines.append(
            f"job {clipped(job.job_id, 60)}: status {shown(job.status)}, {_percent(job)}, "
            f"timeline {shown(job.timeline)}, output {shown(job.output)} in "
            f"{shown(job.directory)}{error}"
        )
    return lines


def _file_lines(file: FileView) -> list[str]:
    lines = [
        f"file: {clipped(str(file.path), PATH_LIMIT)}",
        f"size: {_bytes_text(file.size)}, written {describe_age(file.age)} ago",
    ]
    if file.facts is not None:
        lines.append(f"master: {describe_facts(file.facts)}")
    return lines


def status_lines(view: StatusView) -> list[str]:
    return [
        *_queue_lines(view),
        *([] if view.file is None else _file_lines(view.file)),
        *_finding_lines(view.findings),
        f"status: {_count(view.findings)}",
    ]


def _job_payload(job: JobView) -> dict[str, object]:
    return {
        "id": job.job_id,
        "status": job.status,
        "percent": job.percent,
        "timeline": job.timeline,
        "folder": job.directory,
        "output": job.output,
        "error": job.error,
    }


def status_payload(view: StatusView) -> dict[str, object]:
    queue, file = view.queue, view.file
    return {
        "project": None if queue is None else queue.project,
        "rendering": None if queue is None else queue.rendering,
        "jobs_total": None if queue is None else queue.jobs.total,
        "jobs": [] if queue is None else [_job_payload(job) for job in queue.jobs.jobs],
        "file": None
        if file is None
        else {
            "path": str(file.path),
            "bytes": file.size,
            "age_seconds": round(file.age, 3),
            "facts": None if file.facts is None else facts_as_dict(file.facts),
        },
        "findings": _findings_payload(view.findings),
        "ok": not view.failed,
    }


def review_lines(outcome: ReviewOutcome) -> list[str]:
    """The copy's whole path comes first, so a caller can take the first line as it is."""
    lines = [str(outcome.review)]
    if outcome.master_lufs is not None and outcome.review_lufs is not None:
        lines.append(
            f"loudness: {outcome.review_lufs:.1f} LUFS, master {outcome.master_lufs:.1f} LUFS"
        )
    lines += _finding_lines(outcome.findings)
    ending = "failed, the file is kept" if outcome.failed else "done"
    lines.append(f"review: {ending} ({_count(outcome.findings)})")
    return lines


def review_payload(outcome: ReviewOutcome) -> dict[str, object]:
    return {
        "review": str(outcome.review),
        "master": str(outcome.master),
        "master_lufs": outcome.master_lufs,
        "review_lufs": outcome.review_lufs,
        "gstreamer_audio": outcome.gstreamer_audio,
        "findings": _findings_payload(outcome.findings),
        "ok": not outcome.failed,
    }
