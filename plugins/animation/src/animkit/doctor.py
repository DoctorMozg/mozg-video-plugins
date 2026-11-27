"""`animkit doctor`: which programs and packages animkit finds, and how to get the missing ones."""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from animkit.cdp import find_chrome
from animkit.errors import GraphicsError
from animkit.weights import WeightsCache, WeightsError, pinned_model, weights_dir

LOG = logging.getLogger(__name__)

RHUBARB_VERSION = "1.14.0"
# The pinned models animkit reads; the pins file also holds the ones other plugins read.
MODELS = ("depth-anything-v2-small", "moge-2-vitl-normal")
RHUBARB_RELEASE = (
    "https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/"
    f"v{RHUBARB_VERSION}/Rhubarb-Lip-Sync-{RHUBARB_VERSION}-Linux.zip"
)


@dataclass(frozen=True)
class Finding:
    name: str
    required: bool
    found: str | None
    needed_for: str
    install: str

    def line(self) -> str:
        if self.found is not None:
            return f"{self.name}: {self.found}"
        kind = "missing, required" if self.required else "missing"
        return f"{self.name}: {kind}; needed for {self.needed_for}; install: {self.install}"


class Doctor:
    """Looks for each tool without running it; `which` and `has_module` are swapped in tests."""

    def __init__(
        self,
        which: Callable[[str], str | None] = shutil.which,
        has_module: Callable[[str], bool] = lambda name: importlib.util.find_spec(name) is not None,
        environ: Mapping[str, str] | None = None,
        cache: Callable[[], WeightsCache] = lambda: WeightsCache(weights_dir()),
    ) -> None:
        self._which = which
        self._has_module = has_module
        self._environ = dict(os.environ if environ is None else environ)
        self._cache = cache

    def findings(self) -> list[Finding]:
        return [
            Finding(
                "chrome",
                True,
                self._chrome(),
                "every render",
                "install google-chrome or chromium, or set FFKIT_CHROME to its path",
            ),
            Finding(
                "ffmpeg",
                True,
                self._which("ffmpeg"),
                "every render",
                "install ffmpeg from the system's package manager",
            ),
            Finding(
                "rhubarb",
                False,
                self._which("rhubarb"),
                "lip-sync",
                f"unpack {RHUBARB_RELEASE} and put its rhubarb on the PATH",
            ),
            self._module("vtracer", "vtracer", "PNG and generated art", "vtracer==0.6.15"),
            self._module("psd-tools", "psd_tools", "PSD art", "psd-tools==1.26.1"),
            self._module("onnxruntime", "onnxruntime", "depth", "onnxruntime==1.31.1"),
            *(self._model(name) for name in MODELS),
        ]

    def fetch(self, name: str) -> Path:
        """Fetches one pinned model into the shared cache; its files are checked before kept."""
        if name not in MODELS:
            raise WeightsError(f"animkit reads {', '.join(MODELS)}, not {name!r}")
        folder = self._cache().ensure(pinned_model(name))
        LOG.info("model %s is in %s", name, folder)
        return folder

    def _model(self, name: str) -> Finding:
        # Sizes only: hashing 99 MB on every doctor run is slow, and each use checks the hash.
        model = pinned_model(name)
        looks = self._cache().look(model, hashed=False)
        states = sorted({look.state for look in looks})
        folder = looks[0].path.parent
        found = f"present in {folder}" if states == ["present"] else None
        if states not in (["present"], ["absent"]):
            LOG.warning("model %s in %s is %s", name, folder, ", ".join(states))
        install = (
            f"animkit doctor --fetch {name} ({model.total_bytes / 1e6:.0f} MB, {model.licence})"
        )
        return Finding(name, False, found, model.use.split(":")[0], install)

    def _chrome(self) -> str | None:
        try:
            return find_chrome(self._environ)
        except GraphicsError as error:
            LOG.debug("no Chrome: %s", error)
            return None

    def _module(self, name: str, module: str, needed_for: str, pin: str) -> Finding:
        found = "importable" if self._has_module(module) else None
        return Finding(name, False, found, needed_for, f"python3 -m pip install {pin}")
