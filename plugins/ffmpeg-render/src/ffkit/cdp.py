"""A Chrome DevTools Protocol client over `--remote-debugging-pipe`, stdlib only: NUL-terminated
JSON on file descriptors 3 (to Chrome) and 4 (from Chrome). Every call has a time limit, and
Chrome is killed when the session ends, however it ends.

The source lives in contracts/pagerender/. Plugins install alone and cannot import each other, so
each plugin that renders pages holds a copy under its package, beside an errors module with
GraphicsError; `tools/sync_contracts.py` keeps them identical. Edit the source, never a copy.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import select
import shutil
import subprocess
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any, Literal

from .errors import GraphicsError

LOG = logging.getLogger(__name__)

CHROME_ENV = "FFKIT_CHROME"
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
# Chrome 136 and later ignore the debugging pipe on the default profile, so a temporary one is
# always named. The colour profile is pinned so that the same page draws the same pixels, and
# animations stay on the main thread: a compositor animation was caught at a different sub-pixel
# position from run to run even when paused (measured: 2 of 3 runs of a title differed).
CHROME_FLAGS = (
    "--headless=new",
    "--hide-scrollbars",
    "--force-color-profile=srgb",
    "--mute-audio",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--disable-threaded-animation",
    "--remote-debugging-pipe",
)
# Chrome 139 and later no longer fall back to SwiftShader by themselves, so the GL is named.
# ANGLE on the desktop GL driver runs WebGL on the graphics card, about 12 times faster than
# SwiftShader for a 3D page at 1080x1920; ANGLE on Vulkan left the canvas out of every
# screenshot, so it is never chosen (measured 2026-11-22, one RTX 4090 machine, Chrome stable).
# 2D drawing stays on the CPU rasteriser: on the card an SVG noise filter drew one drawing two ways.
GL_ENV = "FFKIT_GL"
GlMode = Literal["auto", "gpu", "software"]
GL_MODES: tuple[GlMode, ...] = ("auto", "gpu", "software")
Backend = Literal["gpu", "software"]
GL_FLAGS: dict[Backend, tuple[str, ...]] = {
    "gpu": ("--use-angle=gl", "--ignore-gpu-blocklist", "--disable-gpu-rasterization"),
    "software": ("--use-angle=swiftshader", "--enable-unsafe-swiftshader"),
}
SOFTWARE_RENDERERS = ("swiftshader", "llvmpipe", "softpipe")
WEBGL_PROBE = (
    "(() => { const gl = document.createElement('canvas').getContext('webgl2');"
    " if (!gl) return null; const info = gl.getExtension('WEBGL_debug_renderer_info');"
    " return gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER); })()"
)
CALL_TIMEOUT_S = 20.0
# Above the fds a child starts with, so that moving them to 3 and 4 cannot clobber one.
SAFE_FD_FLOOR = 10


def find_chrome(environ: dict[str, str] | None = None) -> str:
    """The Chrome to run: $FFKIT_CHROME, else the first of the usual names on the PATH."""
    env = os.environ if environ is None else environ
    named = env.get(CHROME_ENV)
    if named:
        found = shutil.which(named)
        if found is None:
            raise GraphicsError(f"{CHROME_ENV}={named} is not an executable file")
        return found
    for name in CHROME_NAMES:
        found = shutil.which(name)
        if found:
            return found
    raise GraphicsError(
        f"no Chrome found: install google-chrome or chromium, or set {CHROME_ENV} to its path"
    )


def gl_mode(environ: dict[str, str] | None = None) -> GlMode:
    """The GL the pages get: $FFKIT_GL (auto, gpu or software), auto when it is unset."""
    env = os.environ if environ is None else environ
    named = env.get(GL_ENV, "auto")
    for mode in GL_MODES:
        if named == mode:
            return mode
    raise GraphicsError(f"{GL_ENV}={named!r} is not a GL mode; use {', '.join(GL_MODES)}")


def is_software(renderer: str | None) -> bool:
    """True when WebGL is missing or drawn by a CPU rasteriser rather than a graphics card."""
    return renderer is None or any(name in renderer.lower() for name in SOFTWARE_RENDERERS)


class ChromeSession:
    """One headless Chrome with a throwaway profile. Use as a context manager."""

    def __init__(self, chrome: str | None = None, backend: Backend = "software") -> None:
        if backend not in GL_FLAGS:
            raise GraphicsError(
                f"no GL backend {backend!r}; the backends are {', '.join(GL_FLAGS)}"
            )
        self._chrome = chrome or find_chrome()
        self.backend = backend
        self._profile: Path | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._to_chrome = -1
        self._from_chrome = -1
        self._buffer = b""
        self._next_id = 0
        self._events: deque[dict[str, Any]] = deque()
        self.page_errors: list[str] = []

    def __enter__(self) -> ChromeSession:
        self._profile = Path(tempfile.mkdtemp(prefix="pagerender-chrome-"))
        try:
            self._start()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _start(self) -> None:
        assert self._profile is not None
        read_in, self._to_chrome = os.pipe()
        self._from_chrome, write_out = os.pipe()
        # bash moves the pipe ends to descriptors 3 and 4, where Chrome looks; dash cannot name
        # a descriptor above 9, and these sit above it so that the moves cannot clobber each other.
        child_in = fcntl.fcntl(read_in, fcntl.F_DUPFD, SAFE_FD_FLOOR)
        child_out = fcntl.fcntl(write_out, fcntl.F_DUPFD, SAFE_FD_FLOOR)
        argv = [
            shutil.which("bash") or "/bin/bash",
            "-c",
            f'exec "$0" "$@" 3<&{child_in} 4>&{child_out}',
            self._chrome,
            *CHROME_FLAGS,
            *GL_FLAGS[self.backend],
            f"--user-data-dir={self._profile}",
        ]
        LOG.info("starting %s with %s GL", self._chrome, self.backend)
        try:
            self._process = subprocess.Popen(
                argv,
                pass_fds=(child_in, child_out),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            raise GraphicsError(f"Chrome cannot be started: {error}") from error
        finally:
            for fd in (read_in, write_out, child_in, child_out):
                os.close(fd)

    def close(self) -> None:
        """Ends Chrome (killed: it holds nothing worth a clean exit) and removes its profile."""
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            process.wait()
        for fd in (self._to_chrome, self._from_chrome):
            if fd >= 0:
                os.close(fd)
        self._to_chrome = self._from_chrome = -1
        if self._profile is not None:
            shutil.rmtree(self._profile, ignore_errors=True)
            self._profile = None

    def _receive(self, deadline: float) -> dict[str, Any]:
        while b"\0" not in self._buffer:
            left = deadline - time.monotonic()
            if left <= 0:
                raise GraphicsError("Chrome did not answer in time")
            ready, _, _ = select.select([self._from_chrome], [], [], left)
            if not ready:
                continue
            chunk = os.read(self._from_chrome, 1 << 20)
            if not chunk:
                raise GraphicsError("Chrome closed its debugging pipe: it exited or crashed")
            self._buffer += chunk
        raw, self._buffer = self._buffer.split(b"\0", 1)
        message: dict[str, Any] = json.loads(raw)
        return message

    def _note(self, message: dict[str, Any]) -> None:
        self._events.append(message)
        method = message.get("method")
        params = message.get("params", {})
        if method == "Runtime.exceptionThrown":
            details = params.get("exceptionDetails", {})
            text = details.get("exception", {}).get("description") or details.get("text", "")
            self.page_errors.append(str(text))
        elif method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            args = params.get("args", [])
            self.page_errors.append(
                " ".join(str(a.get("value", a.get("description", ""))) for a in args)
            )

    def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        session: str | None = None,
        timeout: float = CALL_TIMEOUT_S,
    ) -> dict[str, Any]:
        self._next_id += 1
        request: dict[str, Any] = {"id": self._next_id, "method": method, "params": params or {}}
        if session:
            request["sessionId"] = session
        try:
            os.write(self._to_chrome, json.dumps(request).encode() + b"\0")
        except OSError as error:
            raise GraphicsError(f"Chrome cannot be written to ({method}): {error}") from error
        deadline = time.monotonic() + timeout
        while True:
            try:
                message = self._receive(deadline)
            except GraphicsError as error:
                raise GraphicsError(f"{method}: {error}") from error
            if message.get("id") == self._next_id:
                if "error" in message:
                    raise GraphicsError(
                        f"{method}: {message['error'].get('message', message['error'])}"
                    )
                result: dict[str, Any] = message.get("result", {})
                return result
            self._note(message)

    def webgl_renderer(self) -> str | None:
        """What draws WebGL in this Chrome, as a blank page reports it; None without WebGL."""
        target = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        session: str = self.call("Target.attachToTarget", {"targetId": target, "flatten": True})[
            "sessionId"
        ]
        try:
            reply = self.call(
                "Runtime.evaluate", {"expression": WEBGL_PROBE, "returnByValue": True}, session
            )
        finally:
            self.call("Target.closeTarget", {"targetId": target})
        value = reply.get("result", {}).get("value")
        return value if isinstance(value, str) else None

    def wait_event(self, method: str, timeout: float = CALL_TIMEOUT_S) -> dict[str, Any]:
        """The params of the next event named `method`, from those already seen or still to come."""
        deadline = time.monotonic() + timeout
        while True:
            for index, event in enumerate(self._events):
                if event.get("method") == method:
                    del self._events[index]
                    params: dict[str, Any] = event.get("params", {})
                    return params
            try:
                self._note(self._receive(deadline))
            except GraphicsError as error:
                raise GraphicsError(f"waiting for {method}: {error}") from error
