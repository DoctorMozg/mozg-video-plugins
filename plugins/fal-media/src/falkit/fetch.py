"""Fetches the files of one call: download, probe, check, then give them names or set them aside."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

from falkit.expect import Expect
from falkit.fetch_download import Downloaded, Downloader, DownloadError, SizeError
from falkit.fetch_embedding import FORMAT_NAME, EmbeddingError, is_embedding, read_embedding
from falkit.fetch_files import (
    IMAGE_SUFFIXES,
    MAX_FILES,
    PathTakenError,
    discard_part,
    extension_for,
    named_by_type,
    publish,
    quarantine,
    require_stem,
    reserve,
)
from falkit.fetch_frame import FFMPEG, FrameError, extract_last_frame
from falkit.fetch_http import TransportError
from falkit.fetch_mesh import FORMAT_NAME as MESH_FORMAT
from falkit.fetch_mesh import MeshError, is_mesh, read_companion, read_mesh
from falkit.fetch_policy import UrlRefusedError, check_download_url, display_url
from falkit.fetch_probe import FFPROBE, Probe, ProbeError, probe_file
from falkit.fetch_process import ProcessRunner, ToolError, require_tools
from falkit.fetch_verify import verify_file
from falkit.mesh_inspect import MeshInspector
from falkit.models import MODEL_KINDS
from falkit.text import clipped, quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Target:
    """One link to fetch and the name, without a suffix, its file is to get."""

    url: str
    stem: str

    def __post_init__(self) -> None:
        if not isinstance(self.url, str):
            raise ValueError(f"url must be a text, got {quoted(self.url)}")
        require_stem(self.stem)


@dataclass(frozen=True)
class Job:
    """What to fetch, where to put it, and what it has to be."""

    targets: tuple[Target, ...]
    directory: Path
    kind: str | None = None
    expect: Expect = field(default_factory=Expect)
    last_frame: bool = False
    # How much longer than expected a clip may run, for a model whose data says it runs over.
    overrun_s: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.targets, tuple) or not 1 <= len(self.targets) <= MAX_FILES:
            raise ValueError(
                f"targets must be a tuple of 1 to {MAX_FILES} Target, got {quoted(self.targets)}"
            )
        if not all(isinstance(target, Target) for target in self.targets):
            raise ValueError(f"every target must be a Target, got {quoted(self.targets)}")
        stems = [target.stem for target in self.targets]
        if len(set(stems)) != len(stems):
            raise ValueError(f"two files cannot get the same name, got {quoted(stems)}")
        if not isinstance(self.directory, Path) or not self.directory.is_absolute():
            raise ValueError(f"directory must be an absolute Path, got {quoted(self.directory)}")
        if self.kind is not None and self.kind not in MODEL_KINDS:
            raise ValueError(
                f"kind must be one of {', '.join(MODEL_KINDS)} or None, got {quoted(self.kind)}"
            )
        if not isinstance(self.expect, Expect):
            raise ValueError(f"expect must be an Expect, got {quoted(self.expect)}")
        if not isinstance(self.last_frame, bool):
            raise ValueError(f"last_frame must be true or false, got {quoted(self.last_frame)}")
        if not is_number(self.overrun_s) or self.overrun_s < 0:
            raise ValueError(
                f"overrun_s must be a number of seconds from 0, got {quoted(self.overrun_s)}"
            )


@dataclass(frozen=True)
class Fetched:
    """A file that arrived whole, was read by ffprobe and agrees with what was asked for."""

    url: str
    path: Path
    size: int
    sha256: str
    content_type: str | None
    probe: Probe
    frame: Path | None = None
    frame_problem: str | None = None
    # Worth knowing about a kept file, never a reason to refuse it.
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Rejected:
    """A whole file that failed a check; it is kept as `.rejected`, never under its real name."""

    url: str
    path: Path
    size: int
    sha256: str
    content_type: str | None
    problems: tuple[str, ...]
    probe: Probe | None


@dataclass(frozen=True)
class Failed:
    """No usable file: a rule said no (`refused`), or the network or disk failed.
    A whole file that could not be named or set aside stays at `kept`."""

    url: str
    problem: str
    refused: bool
    kept: Path | None = None


Outcome = Fetched | Rejected | Failed


class Fetcher:
    """Runs a job file by file; one file failing does not stop the others."""

    def __init__(self, downloader: Downloader, runner: ProcessRunner) -> None:
        self._downloader = downloader
        self._runner = runner

    def fetch(self, job: Job) -> Iterator[Outcome]:
        """One outcome per url, yielded as each file is done; a missing tool raises right away."""
        if not isinstance(job, Job):
            raise ValueError(f"job must be a Job, got {quoted(job)}")
        self._require_tools(job)
        return self._outcomes(job)

    def _outcomes(self, job: Job) -> Iterator[Outcome]:
        LOG.info("fetching %d file(s) into %s", len(job.targets), job.directory)
        good = 0
        for target in job.targets:
            outcome = self._fetch_one(job, target)
            good += isinstance(outcome, Fetched)
            yield outcome
        LOG.info("fetched %d of %d file(s)", good, len(job.targets))

    def _require_tools(self, job: Job) -> None:
        """A tool that is missing is found now, while the links are still good."""
        require_tools(self._runner, (FFPROBE, FFMPEG) if job.last_frame else (FFPROBE,))

    def _fetch_one(self, job: Job, target: Target) -> Outcome:
        url = target.url
        shown = display_url(url)
        try:
            check_download_url(url)
            slot = reserve(job.directory, target.stem, extension_for(url, job.kind))
            downloaded = self._downloader.download(url, slot)
        except (UrlRefusedError, SizeError, PathTakenError) as error:
            return Failed(shown, clipped(str(error)), refused=True)
        except (DownloadError, TransportError, OSError) as error:
            return Failed(shown, clipped(str(error)), refused=False)
        named = named_by_type(downloaded.slot, job.kind, downloaded.content_type)
        downloaded = replace(downloaded, slot=named)
        try:
            return self._examine(job, shown, downloaded)
        except BaseException:
            discard_part(downloaded.slot)
            raise

    def _examine(self, job: Job, shown: str, downloaded: Downloaded) -> Outcome:
        if is_embedding(downloaded.slot.final):
            return self._examine_embedding(job, shown, downloaded)
        if job.kind == "mesh" or is_mesh(downloaded.slot.final):
            return self._examine_mesh(job, shown, downloaded)
        return self._examine_media(job, shown, downloaded)

    def _examine_media(self, job: Job, shown: str, downloaded: Downloaded) -> Outcome:
        try:
            probe = probe_file(downloaded.slot.part, self._runner)
        except (ProbeError, ToolError) as error:
            return self._set_aside(shown, downloaded, (clipped(str(error)),), None)
        problems = verify_file(probe, downloaded.content_type, job.kind, job.expect, job.overrun_s)
        if problems:
            return self._set_aside(shown, downloaded, problems, probe)
        return self._keep(job, shown, downloaded, probe)

    def _examine_embedding(self, job: Job, shown: str, downloaded: Downloaded) -> Outcome:
        """A cloned voice has no sound and no picture, so only its safetensors layout is checked."""
        # A clone is requested as speech; a plan's expect describes sound and does not apply.
        if job.kind not in (None, "speech"):
            problem = f"it is a voice embedding, but a {job.kind} file was asked for"
            return self._set_aside(shown, downloaded, (problem,), None)
        try:
            read_embedding(downloaded.slot.part)
        except EmbeddingError as error:
            return self._set_aside(shown, downloaded, (clipped(str(error)),), None)
        return self._keep(job, shown, downloaded, Probe(FORMAT_NAME, False, False))

    def _examine_mesh(self, job: Job, shown: str, downloaded: Downloaded) -> Outcome:
        """A 3D model has no sound and no picture, so only its GLB layout is checked."""
        if job.kind not in (None, "mesh"):
            problem = f"it is a 3D model, but a {job.kind} file was asked for"
            return self._set_aside(shown, downloaded, (problem,), None)
        final = downloaded.slot.final
        # The call's thumbnail and texture pictures are read as any picture is.
        if final.suffix in IMAGE_SUFFIXES:
            return self._examine_media(replace(job, kind="image"), shown, downloaded)
        notes: tuple[str, ...] = ()
        try:
            if is_mesh(final):
                mesh = read_mesh(downloaded.slot.part)
                format_name = MESH_FORMAT
                report = MeshInspector().inspect(downloaded.slot.part, mesh)
                notes = (
                    report.summary(),
                    *report.warnings,
                    *(
                        f"needs the glTF extension {name}; a viewer without it drops what it "
                        "carries"
                        for name in mesh.required_extensions
                    ),
                )
            else:
                format_name = read_companion(downloaded.slot.part, final.suffix)
        except MeshError as error:
            return self._set_aside(shown, downloaded, (clipped(str(error)),), None)
        return self._keep(job, shown, downloaded, Probe(format_name, False, False), notes)

    def _set_aside(
        self, shown: str, downloaded: Downloaded, problems: tuple[str, ...], probe: Probe | None
    ) -> Outcome:
        try:
            path = quarantine(downloaded.slot)
        except (PathTakenError, OSError) as error:
            return _stays_as_part(shown, downloaded, f"it could not be set aside: {error}")
        LOG.warning("%s was rejected: %s", shown, "; ".join(problems))
        return Rejected(
            shown,
            path,
            downloaded.size,
            downloaded.sha256,
            downloaded.content_type,
            problems,
            probe,
        )

    def _keep(
        self,
        job: Job,
        shown: str,
        downloaded: Downloaded,
        probe: Probe,
        notes: tuple[str, ...] = (),
    ) -> Outcome:
        try:
            path = publish(downloaded.slot)
        except (PathTakenError, OSError) as error:
            return _stays_as_part(shown, downloaded, f"it could not be named: {error}")
        frame, frame_problem = self._last_frame(job, path, probe)
        LOG.info("%s verified as %s (%d bytes)", shown, path.name, downloaded.size)
        return Fetched(
            shown,
            path,
            downloaded.size,
            downloaded.sha256,
            downloaded.content_type,
            probe,
            frame,
            frame_problem,
            notes,
        )

    def _last_frame(self, job: Job, path: Path, probe: Probe) -> tuple[Path | None, str | None]:
        if not job.last_frame:
            return None, None
        if not probe.has_video or not probe.duration_s:
            return None, "only a video has a last frame"
        try:
            return extract_last_frame(path, probe, self._runner), None
        except (FrameError, PathTakenError, ToolError, OSError) as error:
            return None, clipped(str(error))


def _stays_as_part(shown: str, downloaded: Downloaded, why: str) -> Failed:
    """A whole file is never deleted: it stays as its `.part` and the outcome says where."""
    part = downloaded.slot.part
    LOG.warning("%s: %s; the file stays as %s", shown, why, part.name)
    return Failed(shown, clipped(why), refused=True, kept=part)
