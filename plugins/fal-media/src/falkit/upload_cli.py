"""The `falkit upload` command: puts a media file at the signed address that `upload_file` made."""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_SETUP, PROG, refuse
from falkit.errors import FalError
from falkit.fetch_http import UrllibTransport
from falkit.fetch_policy import UrlRefusedError
from falkit.fetch_process import SubprocessRunner, ToolError
from falkit.report_json import to_json
from falkit.series_consent import ConsentError, ConsentStop
from falkit.upload import Uploaded, Uploader, UploadJob, UploadRefusedError
from falkit.upload_records import (
    FileOrigin,
    UploadRecord,
    UploadRecords,
    UploadRecordsFactory,
    require_file_url,
)
from falkit.upload_render import (
    NOT_GIVEN,
    Recording,
    public_notice,
    uploaded_document,
    uploaded_text,
)
from falkit.validate import require_whole

LOG = logging.getLogger(__name__)

UploaderFactory = Callable[[], Uploader]
ConsentFactory = Callable[[], ConsentStop]


def default_uploader() -> Uploader:
    return Uploader(UrllibTransport(), SubprocessRunner())


def _file(text: str) -> Path:
    if not text.strip():
        raise argparse.ArgumentTypeError("the file needs a name")
    return Path(os.path.abspath(text))


def _header_of(text: str) -> tuple[str, str]:
    """Splits `Name: value` at the first colon; the text is never quoted, it may hold a secret."""
    name, colon, value = text.partition(":")
    if not colon or not name.strip():
        raise ValueError("a --header must be written as 'Name: value'")
    return name.strip(), value.strip()


def _job_of(args: argparse.Namespace) -> UploadJob:
    return UploadJob(
        args.file,
        args.url,
        tuple(_header_of(text) for text in args.header),
        tuple(host.strip().lower() for host in args.allow_host),
        args.keep_metadata,
    )


class _Recorder:
    """Notes the upload of one run; the records are read first, so a broken file stops it early."""

    def __init__(self, records: UploadRecords, file_url: str) -> None:
        self._records = records
        self._file_url = file_url
        self._known = records.read()

    def record(self, uploaded: Uploaded, err: TextIO) -> Recording:
        # `media prepare` names the sources of the bytes; a file sent as it is, is its own source.
        origins = self._known.origins_of(uploaded.sha256) or (
            FileOrigin(str(uploaded.path), uploaded.sha256),
        )
        rows = [
            UploadRecord(
                uploaded.sha256, uploaded.size, self._file_url, uploaded.probe.duration_s, origin
            )
            for origin in origins
        ]
        try:
            for row in rows:
                self._records.add_upload(row)
        except FalError as error:
            LOG.error("%s went up but could not be recorded: %s", uploaded.path.name, error)
            err.write(f"{PROG}: the file went up, but recording it failed: {error}\n")
            err.write(f"{PROG}: its public address is {self._file_url}\n")
            return Recording(self._file_url)
        return Recording(self._file_url, recorded=True)


class UploadCommand:
    name = "upload"
    summary = "put a media file at the signed address that upload_file returned"

    def __init__(
        self,
        uploader: UploaderFactory = default_uploader,
        records: UploadRecordsFactory = UploadRecords.at_default_home,
        consent: ConsentFactory = ConsentStop.here,
    ) -> None:
        # Made when a run needs them, so a wrong option fails before anything is set up.
        self._uploader = uploader
        self._records = records
        self._consent = consent

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "file", type=_file, metavar="FILE", help="the picture, video or sound to upload"
        )
        parser.add_argument(
            "--url",
            required=True,
            metavar="SIGNED_URL",
            help="the upload_url that upload_file returned; it is never printed or logged",
        )
        parser.add_argument(
            "--header",
            action="append",
            default=[],
            metavar="'NAME: VALUE'",
            help="a header that came with the address, repeated for more; no credentials",
        )
        parser.add_argument(
            "--allow-host",
            action="append",
            default=[],
            metavar="HOST",
            help="a host other than fal's that the address may name, repeated for more",
        )
        parser.add_argument(
            "--file-url",
            metavar="FILE_URL",
            help="the file_url that upload_file returned; with it the upload is recorded for plans",
        )
        parser.add_argument(
            "--keep-metadata",
            action="store_true",
            help="upload a file that names a place in its metadata as it is; it is refused without",
        )
        parser.add_argument(
            "--expires-in",
            type=int,
            metavar="SECONDS",
            help="how long the file lives, if it was uploaded with a lifetime; only for the notice",
        )
        parser.add_argument(
            "--json", action="store_true", help="print one JSON document instead of text"
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        job = _job_of(args)
        expires_in = (
            None if args.expires_in is None else require_whole(args.expires_in, "--expires-in", 1)
        )
        _announce_hosts(job, err)
        try:
            recorder = self._recorder(args.file_url)
            self._require_consent(job.path)
            uploaded = self._uploader().upload(job)
        except (UrlRefusedError, UploadRefusedError, ConsentError) as error:
            return refuse(PROG, err, error, EXIT_REFUSED)
        except ToolError as error:
            return refuse(PROG, err, error, EXIT_SETUP)
        err.write(f"{PROG}: notice: {public_notice(expires_in)}\n")
        recording = NOT_GIVEN if recorder is None else recorder.record(uploaded, err)
        out.write(
            to_json(uploaded_document(uploaded, expires_in, recording))
            if args.json
            else uploaded_text(uploaded, recording)
        )
        return EXIT_FAILED if recording.failed else EXIT_OK

    def _require_consent(self, path: Path) -> None:
        problem = self._consent().problem(path)
        if problem is not None:
            LOG.warning("upload of %s refused: no consent", path.name)
            raise UploadRefusedError(problem)

    def _recorder(self, file_url: str | None) -> _Recorder | None:
        # Checked before any byte is sent: a signed address must never reach the records.
        if file_url is None:
            return None
        return _Recorder(self._records(), require_file_url(file_url))


def _announce_hosts(job: UploadJob, err: TextIO) -> None:
    if not job.allowed_hosts:
        return
    hosts = ", ".join(job.allowed_hosts)
    LOG.info("the address may name %s besides the hosts of fal", hosts)
    err.write(f"{PROG}: note: the address may name {hosts} besides the hosts of fal\n")
