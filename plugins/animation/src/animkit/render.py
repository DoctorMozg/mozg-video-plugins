"""Renders a checked scene or 3D stage to a take through the shared page renderer."""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

from animkit.graphics import DATA, GraphicsRenderer, PageJob, Rendered
from animkit.scene_model import Scene
from animkit.stage_model import Stage

LOG = logging.getLogger(__name__)

STAGE_PAGE = DATA / "stage.html"
STAGE3D_PAGE = DATA / "stage3d.html"


class SceneRenderer:
    def __init__(self, graphics: GraphicsRenderer | None = None) -> None:
        self._graphics = graphics or GraphicsRenderer()

    def job(self, scene: Scene) -> PageJob:
        return PageJob(
            page=STAGE_PAGE,
            size=scene.size,
            fps=scene.fps,
            duration_s=scene.duration_s,
            params={"scene": scene.page_params()},
            encoding=scene.encoding,
            mounts=scene.mounts(),
        )

    def render(self, scene: Scene, out: Path) -> Rendered:
        """Renders to `out`, which must be new and end in the suffix of the scene's encoding."""
        LOG.info("rendering %s as %s", out, scene.encoding)
        return self._graphics.render(self.job(scene), out)


def stage_params(stage: Stage) -> dict[str, Any]:
    """The stage as the page reads it: plain JSON, the rate as a number, no local folder."""
    params = asdict(stage)
    params["fps"] = float(stage.fps)
    del params["folder"]
    return params


class StageRenderer:
    def __init__(self, graphics: GraphicsRenderer | None = None) -> None:
        self._graphics = graphics or GraphicsRenderer()

    def job(self, stage: Stage) -> PageJob:
        return PageJob(
            page=STAGE3D_PAGE,
            size=stage.size,
            fps=stage.fps,
            duration_s=stage.duration_s,
            params={"stage": stage_params(stage)},
            encoding=stage.encoding,
            mounts=stage.mounts(),
        )

    def render(self, stage: Stage, out: Path) -> Rendered:
        """Renders to `out`, which must be new and end in the suffix of the stage's encoding."""
        LOG.info("rendering stage %s as %s", out, stage.encoding)
        return self._graphics.render(self.job(stage), out)
