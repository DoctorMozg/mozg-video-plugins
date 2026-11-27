"""Draws blockout views in headless Chromium with three.js and software WebGL, offline.

playwright is imported only here, so the rest of dramakit runs without it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING

from dramakit.blockout_scene import Scene, View
from dramakit.errors import DataFileError, DramaError

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page, Playwright, Route

LOG = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parents[2] / "data"
PLAYWRIGHT_PIN = "1.64.1"
INSTALL_PLAYWRIGHT = f"python3 -m pip install playwright=={PLAYWRIGHT_PIN}"
# The headless shell is all a render needs: about 270 MB on disk (r1248, measured 2026-11-14).
INSTALL_BROWSER = "python3 -m playwright install --only-shell chromium"
# SwiftShader draws WebGL on the CPU, so a machine without a GPU renders the same pictures.
CHROMIUM_ARGS = ("--use-angle=swiftshader", "--enable-unsafe-swiftshader")
# A name that never resolves: every request is answered from the plugin's files or refused.
_ORIGIN = "http://blockout.invalid/"
_PNG_PREFIX = "data:image/png;base64,"
_TIMEOUT_MS = 60_000
_CONTENT_TYPES = {".html": "text/html", ".js": "text/javascript"}


class BlockoutUnavailable(DramaError):
    """playwright, its Chromium or WebGL is missing; the message says how to install it."""


def vendored_files(data: Path = DATA) -> dict[str, Path]:
    """The page's files by the path it asks for, with three.js checked against its pin."""
    pin_path = data / "vendor" / "three.json"
    try:
        pin = json.loads(pin_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise DataFileError(f"cannot read the three.js pin {pin_path}: {error}") from error
    files = {
        "page.html": data / "blockout" / "page.html",
        "blockout.js": data / "blockout" / "blockout.js",
    }
    for name, recorded in pin["files"].items():
        path = data / "vendor" / "three" / name
        found = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        if found != recorded:
            raise DataFileError(
                f"the vendored {path} does not match its pin in {pin_path} "
                f"(sha256 {found}, pinned {recorded}); restore it from three {pin['version']}"
            )
        if name.endswith(".js"):
            files[f"vendor/three/{name}"] = path
    return files


class BlockoutBrowser:
    """One headless Chromium with the blockout page open; use it in a `with` block."""

    def __init__(self, files: Mapping[str, Path] | None = None) -> None:
        self._files = dict(files) if files is not None else vendored_files()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None

    def __enter__(self) -> BlockoutBrowser:
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError as error:
            raise BlockoutUnavailable(
                f"playwright is not installed for this python3; install it with "
                f"`{INSTALL_PLAYWRIGHT}`, then `{INSTALL_BROWSER}`"
            ) from error
        self._playwright = sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch(args=list(CHROMIUM_ARGS))
        except Error as error:
            self.close()
            if "Executable doesn't exist" in str(error):
                raise BlockoutUnavailable(
                    f"playwright {PLAYWRIGHT_PIN} has no Chromium on this machine; install it "
                    f"with `{INSTALL_BROWSER}`"
                ) from error
            raise
        self._page = self._browser.new_page()
        self._page.set_default_timeout(_TIMEOUT_MS)
        self._page.route("**/*", lambda route: route.abort())
        self._page.route(f"{_ORIGIN}**", self._answer)
        self._page.goto(f"{_ORIGIN}page.html")
        self._page.wait_for_function("window.blockoutReady === true")
        LOG.debug("blockout page ready in %s", self._browser.version)
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None

    def webgl_renderer(self) -> str | None:
        """The WebGL renderer Chromium reports, or None when it gives no WebGL 2 context."""
        found = self._open_page().evaluate(
            """() => {
              const gl = document.createElement('canvas').getContext('webgl2');
              if (!gl) return null;
              const info = gl.getExtension('WEBGL_debug_renderer_info');
              return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL)
                          : gl.getParameter(gl.RENDERER);
            }"""
        )
        return found if isinstance(found, str) else None

    def render(self, scene: Scene, view: View) -> bytes:
        """The PNG of one view of the scene."""
        url = self._open_page().evaluate(
            "([plan, view]) => window.renderView(plan, view)", [scene.as_json(), view.as_json()]
        )
        if not isinstance(url, str) or not url.startswith(_PNG_PREFIX):
            raise DramaError(f"the blockout page drew no PNG for view {view.id}")
        return base64.b64decode(url[len(_PNG_PREFIX) :])

    def _open_page(self) -> Page:
        if self._page is None:
            raise DramaError("the blockout browser is used outside its `with` block")
        return self._page

    def _answer(self, route: Route) -> None:
        wanted = route.request.url[len(_ORIGIN) :].split("?", 1)[0]
        path = self._files.get(wanted)
        if path is None:
            LOG.warning("the blockout page asked for %s, which is not shipped; refused", wanted)
            route.abort()
            return
        route.fulfill(path=path, content_type=_CONTENT_TYPES[path.suffix])


def render_scene(scene: Scene, folder: Path, browser: BlockoutBrowser | None = None) -> list[Path]:
    """Writes one PNG per view into `folder` and returns their paths, the isometric one first."""
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    with browser or BlockoutBrowser() as drawing:
        for view in scene.views:
            path = folder / view.file_name
            path.write_bytes(drawing.render(scene, view))
            written.append(path)
    LOG.info("wrote %d blockout view(s) to %s", len(written), folder)
    return written
