"""How `media prepare` shows its work: each file to put up, with the two steps that do it."""

from __future__ import annotations

from falkit.command import PROG
from falkit.estimate_render import JsonObject
from falkit.fetch_render import labelled, more
from falkit.media_files import content_type_of
from falkit.media_links import uploaded_text
from falkit.media_prepare import FormUse, PendingUpload, Preparation, RecordedUse
from falkit.moments import ledger_time
from falkit.text import clipped, exact_json, one_line, shell_word
from falkit.upload_render import public_notice

# The names fal's MCP page gives: the tool, and the two addresses of its answer.
MCP_TOOL = "upload_file"
UPLOAD_URL = "UPLOAD_URL"
FILE_URL = "FILE_URL"
_FORM_CHARS = 80


def _arguments(upload: PendingUpload) -> dict[str, object]:
    """What `upload_file` is called with to get the addresses for this file."""
    return {
        "prepare_upload": True,
        "file_name": upload.media.path.name,
        "file_size": upload.media.record.size,
    }


def _command(upload: PendingUpload) -> str:
    path = shell_word(str(upload.media.path))
    return f"{PROG} upload {path} --url {UPLOAD_URL} --file-url {FILE_URL}"


def _use_text(use: FormUse) -> str:
    return f"{clipped(use.text, _FORM_CHARS)} ({use.place})"


def _upload_lines(upload: PendingUpload) -> list[str]:
    record, path = upload.media.record, upload.media.path
    uses = "; ".join(_use_text(use) for use in upload.uses)
    lines = [
        labelled("file", str(path)),
        more(f"{record.size} bytes, {content_type_of(path)}, sha256 {record.sha256}"),
        more(f"for {uses}"),
        labelled("step 1", f"MCP {MCP_TOOL}: {exact_json(_arguments(upload), indent=None)}"),
        labelled("step 2", _command(upload)),
        more(f"{UPLOAD_URL} is the upload_url of that answer, and it stays private"),
        more(f"{FILE_URL} is its file_url; pass each returned header as --header 'NAME: VALUE'"),
    ]
    return lines + [labelled("note", note) for note in upload.media.notes]


def _age_text(item: RecordedUse) -> str:
    if item.uploaded_at is None or item.age_s is None:
        return ""
    return f", {uploaded_text(item.uploaded_at, item.age_s)}"


def _closing_lines(path: str, result: Preparation) -> list[str]:
    lines = [
        labelled("recorded", f"{_use_text(item.use)} is {item.url}{_age_text(item)}")
        for item in result.recorded
    ]
    if result.pending:
        lines.append(labelled("public", public_notice(None)))
    if not result.problems:
        go_on = f"{PROG} plan next {shell_word(path)}"
        lines.append(
            labelled("then", f"once every file is up: {go_on}" if result.pending else go_on)
        )
    return lines


def prepared_text(path: str, result: Preparation) -> str:
    """The files to put up, what is up already, and how to go on; the problems are not here."""
    name = one_line(result.request)
    if not result.pending and not result.recorded:
        if result.problems:
            return ""
        return f"request {name} names no local media, so there is nothing to prepare\n"
    if result.pending:
        headline = f"request {name}: {len(result.pending)} file(s) to upload"
    elif result.problems:
        headline = f"request {name}: no file can go up until its problems are mended"
    else:
        headline = f"request {name}: every local file is already uploaded"
    blocks = [[headline], *(_upload_lines(upload) for upload in result.pending)]
    blocks.append(_closing_lines(path, result))
    return "\n\n".join("\n".join(block) for block in blocks if block) + "\n"


def problems_text(path: str, result: Preparation) -> str:
    """The problems that stopped the request, listed as `plan check` lists them."""
    count = f"{len(result.problems)} problem(s) in the media of request {one_line(result.request)}"
    lines = [f"{one_line(path)}: {count}", *(f"  {one_line(item)}" for item in result.problems)]
    return "\n".join(lines) + "\n"


def _use_document(use: FormUse) -> JsonObject:
    return {"request": use.request, "input": use.place, "form": use.text}


def _recorded_document(item: RecordedUse) -> JsonObject:
    found: JsonObject = {**_use_document(item.use), "url": item.url}
    if item.uploaded_at is not None and item.age_s is not None:
        found.update(uploaded_at=ledger_time(item.uploaded_at), age_s=round(item.age_s))
    return found


def _upload_document(upload: PendingUpload) -> JsonObject:
    record, path = upload.media.record, upload.media.path
    return {
        "path": str(path),
        "file_name": path.name,
        "bytes": record.size,
        "content_type": content_type_of(path),
        "sha256": record.sha256,
        "uses": [_use_document(use) for use in upload.uses],
        "notes": list(upload.media.notes),
        "upload_file": _arguments(upload),
        "upload_command": _command(upload),
    }


def prepared_document(path: str, result: Preparation) -> JsonObject:
    return {
        "plan": path,
        "request": result.request,
        "ok": not result.problems,
        "uploads": [_upload_document(upload) for upload in result.pending],
        "recorded": [_recorded_document(item) for item in result.recorded],
        "problems": list(result.problems),
        "notice": public_notice(None) if result.pending else None,
    }
