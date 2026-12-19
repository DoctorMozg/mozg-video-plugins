"""Renders an HTML page to a ProRes 4444 clip with an alpha channel, or to an opaque H.264 clip:
Chrome seeks the page to each frame's time and takes a screenshot, and ffmpeg encodes the PNGs.

The page contract is `window.__duration` (seconds) and `window.__seek(t)` (a function that puts
the page at time t and returns a promise); data/ffkit-page.js gives a page both.

The source lives in contracts/pagerender/. Plugins install alone and cannot import each other, so
each plugin that renders pages holds a copy under its package, beside an errors module with
GraphicsError; `tools/sync_contracts.py` keeps them identical. Edit the source, never a copy.
"""

from __future__ import annotations

import base64
import http.server
import json
import logging
import mimetypes
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, NamedTuple

from .cdp import Backend, ChromeSession, gl_mode, is_software
from .errors import GraphicsError

LOG = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parents[2] / "data"
HELPER_URL = "/__ffkit/"
SEEK_TIMEOUT_S = 30.0
LOAD_TIMEOUT_S = 30.0
# Chrome's side of a frame is bounded by its own call limits, so the encoder only has to be watched
# for taking no frame at all; a slow page that keeps drawing is never cut off.
ENCODE_STALL_S = 4 * SEEK_TIMEOUT_S
STDERR_SHOWN = 1500
MAX_FRAMES = 60 * 60 * 30
# The matrix and range are named, so that a graphic and the film it goes over are read alike.
SCALE_TO_TV = (
    "scale=in_range=pc:out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int"
)
COLOUR_TAGS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709")
Encoding = Literal["prores4444", "h264"]
# H.264 drops the alpha channel, so it is for pages that paint every pixel of the frame.
CODEC_ARGS: dict[Encoding, tuple[str, ...]] = {
    "prores4444": (
        "-vf", f"{SCALE_TO_TV},format=yuva444p10le",
        "-c:v", "prores_ks", "-profile:v", "4444", "-vendor", "apl0",
        "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", *COLOUR_TAGS,
        "-map_metadata", "-1", "-f", "mov",
    ),
    "h264": (
        "-vf", f"{SCALE_TO_TV},format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", *COLOUR_TAGS,
        "-movflags", "+faststart", "-map_metadata", "-1", "-f", "mp4",
    ),
}  # fmt: skip
SUFFIXES: dict[Encoding, str] = {"prores4444": ".mov", "h264": ".mp4"}


@dataclass(frozen=True)
class PageJob:
    """What to render: `page` at `size` and `fps`, for `duration_s` (the page's own when None).
    `params` becomes window.__params; `mounts` maps a URL prefix to a folder the page may read."""

    page: Path
    size: tuple[int, int]
    fps: Fraction
    duration_s: float | None = None
    params: Mapping[str, Any] = field(default_factory=dict)
    mounts: Mapping[str, Path] = field(default_factory=dict)
    encoding: Encoding = "prores4444"


class _StallGuard:
    """Kills a process that has not been kicked for `limit` seconds, and says that it did."""

    def __init__(self, process: subprocess.Popen[bytes], limit: float) -> None:
        if limit <= 0:
            raise GraphicsError(f"a stall limit must be above 0 s, got {limit}")
        self.fired = False
        self._process = process
        self._limit = limit
        self._last = time.monotonic()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def __enter__(self) -> _StallGuard:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()

    def kick(self) -> None:
        self._last = time.monotonic()

    def _watch(self) -> None:
        while not self._stop.wait(min(1.0, self._limit / 4)):
            if time.monotonic() - self._last > self._limit:
                LOG.warning("no frame reached ffmpeg for %.0f s; stopping it", self._limit)
                self.fired = True
                self._process.kill()
                return


class GlBackend(NamedTuple):
    kind: Backend
    renderer: str | None


@dataclass(frozen=True)
class Rendered:
    path: Path
    frames: int
    seconds: float
    # What drew WebGL, as Chrome reported it; None when Chrome had no WebGL at all.
    gl: str | None = None


@dataclass(frozen=True)
class PageSample:
    """The page at `moment`: its PNG (None when not asked) and what the probe expression gave."""

    moment: float
    png: bytes | None
    probe: Any = None


class _Files(http.server.BaseHTTPRequestHandler):
    """Serves the mounted folders of one render to the local page, and nothing else."""

    server: _Server

    def do_GET(self) -> None:
        url = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        target = self.server.locate(url)
        if target is None or not target.is_file():
            self.server.misses.append(url)
            self.send_error(404)
            return
        body = target.read_bytes()
        kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, mounts: Mapping[str, Path]) -> None:
        super().__init__(("127.0.0.1", 0), _Files)
        self.mounts = sorted(mounts.items(), key=lambda item: -len(item[0]))
        self.misses: list[str] = []

    def locate(self, url: str) -> Path | None:
        for prefix, root in self.mounts:
            if url.startswith(prefix):
                # Checked by name, not resolved: a symlinked folder of the page is served, and `..`
                # still cannot climb out of the mount.
                rest = os.path.normpath(url[len(prefix) :].lstrip("/") or ".")
                if rest == ".." or rest.startswith("../"):
                    return None
                return root / rest
        return None

    def unserved(self) -> list[str]:
        """Files the page asked for and did not get; Chrome's own favicon request is no fault."""
        return sorted({url for url in self.misses if url != "/favicon.ico"})


def _rate_text(rate: Fraction) -> str:
    return str(rate.numerator) if rate.denominator == 1 else f"{rate.numerator}/{rate.denominator}"


def frame_count(duration_s: float, fps: Fraction) -> int:
    frames = round(Fraction(duration_s).limit_denominator(1000) * fps)
    if not 1 <= frames <= MAX_FRAMES:
        raise GraphicsError(
            f"{duration_s} s at {fps} fps is {frames} frames; allowed 1..{MAX_FRAMES}"
        )
    return frames


class GraphicsRenderer:
    def __init__(self, chrome: str | None = None, ffmpeg: str | None = None) -> None:
        self._chrome = chrome
        self._ffmpeg = ffmpeg or shutil.which("ffmpeg")
        self._backend: GlBackend | None = None

    def backend(self) -> GlBackend:
        """The GL backend and what draws WebGL on it, settled once per renderer: $FFKIT_GL=auto
        takes the graphics card when Chrome finds one there and SwiftShader otherwise."""
        if self._backend is not None:
            return self._backend
        mode = gl_mode()
        if mode == "software":
            with ChromeSession(self._chrome, "software") as chrome:
                self._backend = GlBackend("software", chrome.webgl_renderer())
            return self._backend
        with ChromeSession(self._chrome, "gpu") as chrome:
            found = chrome.webgl_renderer()
        if not is_software(found):
            LOG.info("WebGL draws on %s", found)
            self._backend = GlBackend("gpu", found)
        elif mode == "gpu":
            raise GraphicsError(
                f"FFKIT_GL=gpu, but Chrome draws WebGL on {found or 'nothing'}; check the "
                "graphics driver, or set FFKIT_GL=software or auto"
            )
        else:
            with ChromeSession(self._chrome, "software") as chrome:
                fallback = chrome.webgl_renderer()
            LOG.warning("no graphics card for WebGL (%s); pages draw on %s", found, fallback)
            self._backend = GlBackend("software", fallback)
        return self._backend

    def render(self, job: PageJob, out: Path) -> Rendered:
        """Renders `job` to `out`, which must not exist; a failed run leaves nothing behind."""
        if self._ffmpeg is None:
            raise GraphicsError("ffmpeg is not on the PATH of this run")
        if not job.page.is_file():
            raise GraphicsError(f"the page is not there: {job.page}")
        suffix = SUFFIXES.get(job.encoding)
        if suffix is None:
            raise GraphicsError(
                f"no encoding {job.encoding!r}; the encodings are {', '.join(SUFFIXES)}"
            )
        if job.encoding == "h264" and any(side % 2 for side in job.size):
            raise GraphicsError(f"H.264 needs an even width and height, got {job.size}")
        if out.suffix != suffix:
            raise GraphicsError(
                f"the output of a {job.encoding} render must be a {suffix} file, got {out}"
            )
        if os.path.lexists(out):
            raise GraphicsError(f"{out} already exists; the renderer never overwrites a file")
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.name + ".part")
        try:
            fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            raise GraphicsError(f"{part} exists: another run may be writing it") from None
        os.close(fd)
        try:
            rendered = self._run(job, part)
            try:
                os.link(part, out)
            except FileExistsError:
                raise GraphicsError(f"{out} appeared during the render; not overwritten") from None
        finally:
            part.unlink(missing_ok=True)
        return Rendered(out, rendered[0], rendered[1], self.backend().renderer)

    def sample(
        self,
        job: PageJob,
        moments: Sequence[float],
        probe: str | None = None,
        screenshot: bool = True,
    ) -> list[PageSample]:
        """The page at each of `moments` (seconds, within 0 to its duration): a PNG and, when
        `probe` is a JavaScript expression, its JSON-able value read after the seek."""
        if not job.page.is_file():
            raise GraphicsError(f"the page is not there: {job.page}")
        if not moments:
            raise GraphicsError("sample needs at least one moment")
        mounts = {"/": job.page.parent, HELPER_URL: DATA, **job.mounts}
        with ChromeSession(self._chrome, self.backend().kind) as chrome:
            server = _Server(mounts)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                session = self._open(chrome, job, server.server_address[1])
                seconds = self._duration(chrome, session, job)
                late = [each for each in moments if not 0 <= each <= seconds]
                if late:
                    raise GraphicsError(
                        f"{job.page.name} lasts {seconds:.3f} s; moments outside 0 to that: "
                        f"{', '.join(f'{each:g}' for each in late)}"
                    )
                found = [
                    self._sample_at(chrome, session, each, probe, screenshot) for each in moments
                ]
                self._refuse_broken(chrome, server, job)
            finally:
                server.shutdown()
                server.server_close()
        return found

    def _sample_at(
        self, chrome: ChromeSession, session: str, moment: float, probe: str | None, shot: bool
    ) -> PageSample:
        self._seek(chrome, session, moment)
        value = None
        if probe is not None:
            reply = chrome.call(
                "Runtime.evaluate",
                {"expression": probe, "awaitPromise": True, "returnByValue": True},
                session,
                SEEK_TIMEOUT_S,
            )
            if "exceptionDetails" in reply:
                problem = reply["exceptionDetails"].get("exception", {}).get("description", "")
                raise GraphicsError(f"the probe threw at {moment:.3f} s: {problem}")
            value = reply["result"].get("value")
        png = None
        if shot:
            png = base64.b64decode(self._screenshot(chrome, session)["data"])
        return PageSample(moment, png, value)

    @staticmethod
    def _seek(chrome: ChromeSession, session: str, moment: float) -> None:
        seek = chrome.call(
            "Runtime.evaluate",
            {"expression": f"window.__seek({moment!r})", "awaitPromise": True},
            session,
            SEEK_TIMEOUT_S,
        )
        if "exceptionDetails" in seek:
            problem = seek["exceptionDetails"].get("exception", {}).get("description", "")
            raise GraphicsError(f"__seek({moment:.3f}) threw: {problem}")

    @staticmethod
    def _screenshot(chrome: ChromeSession, session: str) -> dict[str, Any]:
        return chrome.call(
            "Page.captureScreenshot",
            {"format": "png", "optimizeForSpeed": True},
            session,
            SEEK_TIMEOUT_S,
        )

    def _run(self, job: PageJob, part: Path) -> tuple[int, float]:
        mounts = {"/": job.page.parent, HELPER_URL: DATA, **job.mounts}
        # Chrome starts before the server thread, so no thread exists while it is forked.
        with ChromeSession(self._chrome, self.backend().kind) as chrome:
            server = _Server(mounts)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                session = self._open(chrome, job, server.server_address[1])
                seconds = self._duration(chrome, session, job)
                self._refuse_broken(chrome, server, job)
                frames = frame_count(seconds, job.fps)
                self._encode(chrome, session, job, part, frames)
                self._refuse_broken(chrome, server, job)
            finally:
                server.shutdown()
                server.server_close()
        return frames, seconds

    def _open(self, chrome: ChromeSession, job: PageJob, port: int) -> str:
        width, height = job.size
        target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        session: str = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})[
            "sessionId"
        ]
        for domain in ("Page", "Runtime"):
            chrome.call(f"{domain}.enable", session=session)
        chrome.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
            session,
        )
        chrome.call(
            "Emulation.setDefaultBackgroundColorOverride",
            {"color": {"r": 0, "g": 0, "b": 0, "a": 0}},
            session,
        )
        injected = f"window.__params = {json.dumps(dict(job.params))};"
        chrome.call("Page.addScriptToEvaluateOnNewDocument", {"source": injected}, session)
        url = f"http://127.0.0.1:{port}/{urllib.parse.quote(job.page.name)}"
        chrome.call("Page.navigate", {"url": url}, session)
        chrome.wait_event("Page.loadEventFired", LOAD_TIMEOUT_S)
        return session

    def _duration(self, chrome: ChromeSession, session: str, job: PageJob) -> float:
        """Waits for fonts and the page's own readiness, then checks the contract."""
        probe = (
            "(async () => { await document.fonts.ready; if (window.__ready) await window.__ready;"
            " return JSON.stringify({duration: window.__duration,"
            " seek: typeof window.__seek}); })()"
        )
        reply = chrome.call(
            "Runtime.evaluate",
            {"expression": probe, "awaitPromise": True, "returnByValue": True},
            session,
            LOAD_TIMEOUT_S,
        )
        if "exceptionDetails" in reply:
            problem = reply["exceptionDetails"].get("exception", {}).get("description", "")
            raise GraphicsError(
                f"{job.page.name} failed while loading: {problem}{self._why(chrome)}"
            )
        found = json.loads(reply["result"]["value"])
        duration = found.get("duration")
        if found["seek"] != "function" or not isinstance(duration, int | float) or duration <= 0:
            raise GraphicsError(
                f"{job.page.name} breaks the page contract: it needs window.__duration (seconds, "
                f"got {duration!r}) and window.__seek(t) (got {found['seek']}); include "
                f"{HELPER_URL}ffkit-page.js{self._why(chrome)}"
            )
        return float(job.duration_s if job.duration_s is not None else duration)

    @staticmethod
    def _refuse_broken(chrome: ChromeSession, server: _Server, job: PageJob) -> None:
        """A file the page could not load or a script that threw leaves frames blank or wrong,
        so the render fails instead of encoding them."""
        missing = server.unserved()
        if missing:
            raise GraphicsError(
                f"{job.page.name} asked for files that are not there: {', '.join(missing)}; the "
                f"page may read only its own folder and the mounts{GraphicsRenderer._why(chrome)}"
            )
        if chrome.page_errors:
            raise GraphicsError(
                f"{job.page.name} failed while rendering: {'; '.join(chrome.page_errors)}"
            )

    @staticmethod
    def _why(chrome: ChromeSession) -> str:
        return f"; page errors: {'; '.join(chrome.page_errors)}" if chrome.page_errors else ""

    def _encode(
        self, chrome: ChromeSession, session: str, job: PageJob, part: Path, frames: int
    ) -> None:
        assert self._ffmpeg is not None
        argv = [
            self._ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y",
            "-f", "image2pipe", "-framerate", _rate_text(job.fps), "-c:v", "png", "-i", "-",
            *CODEC_ARGS[job.encoding], str(part),
        ]  # fmt: skip
        with tempfile.TemporaryFile() as errors:
            encoder = subprocess.Popen(argv, stdin=subprocess.PIPE, stderr=errors)
            started = time.monotonic()
            with _StallGuard(encoder, ENCODE_STALL_S) as guard:
                try:
                    written = self._frames(chrome, session, job, frames, encoder, guard)
                    assert encoder.stdin is not None
                    flush_failed = False
                    try:
                        encoder.stdin.close()
                    except BrokenPipeError:
                        # Buffered frames can reach the broken pipe only during the final flush.
                        flush_failed = True
                    status = encoder.wait()
                except BaseException:
                    encoder.kill()
                    encoder.wait()
                    raise
            took = time.monotonic() - started
            errors.seek(0)
            tail = errors.read().decode(errors="replace").strip()[-STDERR_SHOWN:]
        pace = f"the page drew {written} frame(s) at {took / max(written, 1):.2f} s a frame"
        if guard.fired:
            raise GraphicsError(
                f"the encode stalled: ffmpeg took no frame for {ENCODE_STALL_S:.0f} s and was "
                f"stopped at frame {written} of {frames}; {pace}"
            )
        if written < frames or flush_failed:
            raise GraphicsError(
                f"ffmpeg stopped reading at frame {written} of {frames} (status {status}); "
                f"{pace}: {tail}"
            )
        if status != 0:
            raise GraphicsError(f"ffmpeg failed with status {status}: {tail}")
        LOG.info("%d frame(s) in %.1f s, %.1f fps", frames, took, frames / took)

    def _frames(
        self,
        chrome: ChromeSession,
        session: str,
        job: PageJob,
        frames: int,
        encoder: subprocess.Popen[bytes],
        guard: _StallGuard,
    ) -> int:
        """How many frames reached the encoder: all of them, or those before it stopped reading."""
        assert encoder.stdin is not None
        for index in range(frames):
            moment = float(index / job.fps)
            self._seek(chrome, session, moment)
            shot = self._screenshot(chrome, session)
            try:
                encoder.stdin.write(base64.b64decode(shot["data"]))
            except BrokenPipeError:
                return index
            guard.kick()
        return frames
