"""A workshop is a folder where one piece goes down the suite: export, deliver, bind, plan."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

from jsonschema import Draft202012Validator

from .media import Media
from .suite import REPO, Run, Suite

Json = dict[str, Any]

EXAMPLES = REPO / "contracts" / "production-package" / "examples"
LEDGER_SCHEMA = REPO / "contracts" / "generation-ledger" / "schema.json"
SPEECH_SECONDS = 3.0
LINK_KEYS = ("shot_id", "narration_id", "cue_id")
# The suffix a delivered file gets, by the kind of the request that made it.
DELIVERED_SUFFIX = {"video": ".mov", "image": ".png", "speech": ".flac", "music": ".flac"}


def example(name: str) -> Json:
    """The production-package example of that name, as a document to edit."""
    document: Json = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    return document


def load(path: Path) -> Json:
    document: Json = json.loads(path.read_text(encoding="utf-8"))
    return document


class Wanted(NamedTuple):
    """A file a package names: how long it runs, and whether a clip of it has sound."""

    seconds: float = 1.0
    sound: bool = False


def local_files(package: Json) -> dict[str, Wanted]:
    """Every file of its own folder that a package names, as long as the package says."""
    found: dict[str, Wanted] = {}
    for asset in package.get("assets", []):
        if "file" in asset:
            found[asset["file"]] = Wanted()
    for clip in package.get("footage", []):
        found[clip["file"]] = Wanted(clip["duration_s"], clip.get("has_audio", False))
        if "transcript_ref" in clip:
            found[clip["transcript_ref"]] = Wanted()
    for cue in package.get("audio_cues", []):
        if "file" in cue:
            found[cue["file"]] = Wanted(2.0)
    if "song" in package["brief"]:
        song = package["brief"]["song"]
        found[song["file"]] = Wanted(song["length_s"])
    return found


@dataclass(frozen=True)
class Exported:
    """A package and the two documents `dramakit package export` made of it."""

    package: Path
    plan: Path
    skeleton: Path


@dataclass(frozen=True)
class Conformed:
    """A conform plan and the command that wrote it; a blocked plan is written and exits 1."""

    plan: Json
    run: Run


@dataclass(frozen=True)
class Bound:
    """A manifest `dvr-manifest bind` wrote, and what the command said about it."""

    manifest: Path
    run: Run


class Workshop:
    """One folder, one suite: the steps leave their files in `package`, `out` and `delivery`."""

    def __init__(self, folder: Path, media: Media) -> None:
        self.suite = Suite(folder)
        self._media = media
        self._package = folder / "package"
        self._out = folder / "out"
        self._delivery = folder / "delivery"
        for each in (self._package, self._out, self._delivery):
            each.mkdir(parents=True, exist_ok=True)

    def place(self, package: Json) -> Path:
        """Writes the package with its script and a real file at every other path it names."""
        script = package["script"]["file"]
        shutil.copyfile(EXAMPLES / script, self._package / script)
        for name, wanted in local_files(package).items():
            self._media.make(self._package / name, wanted.seconds, sound=wanted.sound)
        path = self._package / f"{package['package_id']}.json"
        path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
        return path

    def export(self, package: Path) -> Exported:
        """The generation plan and the manifest skeleton of the package; both must be written."""
        plan, skeleton = self._out / "plan.json", self._out / "skeleton.json"
        self.suite.dramakit("package", "export", package, "--generation-plan", plan).succeeded()
        self.suite.dramakit(
            "package", "export", package, "--assembly-manifest", skeleton
        ).succeeded()
        return Exported(package, plan, skeleton)

    def check(self, package: Path) -> Json:
        """The report of `dramakit check` on a package; it may find errors, it must run."""
        run = self.suite.dramakit("check", "--json", package)
        if run.status not in (0, 1):
            raise AssertionError(run.report)
        report: Json = json.loads(run.out)
        return report

    def deliver(self, plan: Path, *, sounding: Collection[str] = ()) -> Path:
        """The ledger of a run that did every request of the plan, with a real file for each.

        A clip has sound when its request promises it or its id is in `sounding`: a generator
        that takes a target audio gives no such promise, yet its output plays that sound.
        """
        document = load(plan)
        entries = [
            self._entry(number, document["plan_id"], request, request["id"] in sounding)
            for number, request in enumerate(document["requests"], 1)
        ]
        schema = json.loads(LEDGER_SCHEMA.read_text(encoding="utf-8"))
        ledger: Json = {
            "contract_version": schema["properties"]["contract_version"]["const"],
            "ledger_id": f"{document['plan_id']}-ledger",
            "plan_id": document["plan_id"],
            "created_at": "2026-10-29T09:30:00Z",
            "entries": entries,
        }
        Draft202012Validator(schema).validate(ledger)
        path = self._delivery / "ledger.json"
        path.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
        return path

    def supply(self, ledger: Json, lengths: Mapping[str, Wanted]) -> Path:
        """A ledger written elsewhere, with a real file for each file it names, as `lengths` says
        by the shot, narration line or cue an entry links; the entries say their new bytes and hash.
        """
        document = copy.deepcopy(ledger)
        for entry in document["entries"]:
            wanted = _wanted_by_link(entry.get("links", {}), lengths)
            entry["files"] = [
                {**file, **self._file_record(file["path"], wanted)}
                for file in entry.get("files", [])
            ]
        path = self._delivery / "ledger.json"
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        return path

    def save(self, document: Json, name: str) -> Path:
        """Writes a document next to the others the steps made, and gives its path."""
        path = self._out / name
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        return path

    def relink(self, ledger: Path, step_id: str, links: Json, name: str) -> Path:
        """A copy of the ledger, beside it, where the entry of one step names other links."""
        document = load(ledger)
        step = next(entry for entry in document["entries"] if entry["step_id"] == step_id)
        step["links"] = links
        copy = ledger.with_name(name)
        copy.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        return copy

    def bind(self, skeleton: Path, ledger: Path, name: str = "bound") -> Bound:
        """The skeleton bound to what the ledger delivered; the command must succeed."""
        manifest = self._out / f"{name}.json"
        run = self.suite.dvr_manifest(
            "bind", "--skeleton", skeleton, "--ledger", ledger, "--out", manifest
        ).succeeded()
        return Bound(manifest, run)

    def conform(self, manifest: Path, name: str = "conform") -> Conformed:
        """The conform plan of a manifest; a plan that was not written at all fails the test."""
        path = self._out / f"{name}.json"
        run = self.suite.dvr_conform("plan", "--manifest", manifest, "--out", path)
        if not path.exists():
            raise AssertionError(run.report)
        return Conformed(load(path), run)

    def _entry(self, number: int, plan_id: str, request: Json, sound: bool) -> Json:
        """The ledger entry of a verified request; its file lies under `delivery/generated`."""
        name = f"{request['id']}{DELIVERED_SUFFIX[request['kind']]}"
        promised = request.get("expect", {}).get("has_audio", False)
        wanted = Wanted(_seconds(request), promised or sound)
        canonical = json.dumps(request["input"], sort_keys=True, separators=(",", ":"))
        return {
            "tool_use_id": f"toolu_chain_{number:02d}",
            "step_id": request["id"],
            "plan_id": plan_id,
            "endpoint": request["endpoint"],
            "input_sha256": hashlib.sha256(canonical.encode()).hexdigest(),
            "state": "verified",
            "usd_reserved": 0,
            "usd_charged": 0,
            "started_at": "2026-10-29T09:00:00Z",
            "ended_at": "2026-10-29T09:00:20Z",
            "files": [self._file_record(f"generated/{name}", wanted)],
            "links": request.get("links", {}),
        }

    def _file_record(self, relative: str, wanted: Wanted) -> Json:
        """Makes the file under the delivery folder, and gives what a ledger records of it."""
        made = self._media.make(self._delivery / relative, wanted.seconds, sound=wanted.sound)
        data = made.read_bytes()
        return {"path": relative, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _wanted_by_link(links: Json, lengths: Mapping[str, Wanted]) -> Wanted:
    """The file wanted for an entry by the shot, narration line or cue it links; else a default."""
    for key in LINK_KEYS:
        if links.get(key) in lengths:
            return lengths[links[key]]
    return Wanted()


def _seconds(request: Json) -> float:
    """How long the file of a request runs: the length it promised, else the usual speech."""
    promised = request.get("expect", {}).get("duration_s")
    if promised is not None:
        return float(promised)
    if "music_length_ms" in request["input"]:
        return float(request["input"]["music_length_ms"]) / 1000
    return SPEECH_SECONDS


MakeWorkshop = Callable[[str], Workshop]
