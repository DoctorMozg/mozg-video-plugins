"""The example manifests of the contract, copied to a folder with a stand-in for every file."""

from __future__ import annotations

import json
from pathlib import Path

from conform_docs import NOW, ScriptedProber, sound_facts, video_facts
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import ConformPlanner, PlanOptions
from dvrkit.conform_run import StaleMode
from dvrkit.manifest_checks import media_path
from dvrkit.probe_rules import ProbeRules

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "contracts" / "assembly-manifest" / "examples"


class ExampleFolder:
    """An example manifest copied to a folder, with a stand-in for every file it names; an example
    that is an episode of a series is copied without its series block, so its main line plans."""

    def __init__(self, folder: Path, name: str) -> None:
        self.manifest = folder / "manifest.json"
        data = (EXAMPLES_DIR / f"{name}.json").read_bytes()
        self.document = json.loads(data)
        if self.document["project"].pop("series", None) is not None:
            data = (json.dumps(self.document, indent=2, ensure_ascii=False) + "\n").encode()
        self.manifest.write_bytes(data)
        self.prober = ScriptedProber()
        self.promised: dict[Path, str] = {}
        project = self.document["project"]
        size, fps = (project["width"], project["height"]), int(project["timeline_fps"])
        for entry in self.document["shots"]:
            if "file" in entry:
                path = self._stand_in(entry)
                frames = round(entry["planned_s"] * fps) + 1
                self.prober.script[path] = video_facts(path, frames, fps=fps, size=size)
        for entry in self.document.get("stems", []):
            if "file" in entry:
                path = self._stand_in(entry)
                self.prober.script[path] = sound_facts(path, entry.get("duration_s", 4) + 0.5)

    def _stand_in(self, entry: dict[str, object]) -> Path:
        path = media_path(self.document, self.manifest.parent, str(entry["file"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"stand-in")
        self.promised[path] = str(entry["sha256"])
        return path

    def plan(self, *, stale: StaleMode = "gap") -> ConformPlan:
        planner = ConformPlanner(self.prober, self.promised.__getitem__, lambda: NOW, ProbeRules())
        return planner.plan(self.manifest, PlanOptions(stale=stale))
