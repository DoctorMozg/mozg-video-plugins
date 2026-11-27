"""A pick between two passed takes of a key shot reaches the cut: falkit's ledger export keeps the
take the user's applied pick names, and dvr-manifest bind takes the take the export keeps."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from falkit.billable_request import read_marker
from falkit.config import data_home
from falkit.ledger import Ledger
from falkit.ledger_pick import PICK_TOPIC, TakePick, pick_fields
from falkit.request_hash import input_sha256

from .media import Media
from .reading import row_of, sha256_of
from .suite import requires_programs
from .workshop import Json, Workshop, load

pytestmark = requires_programs

PLAN_ID = "picked-clip"
STEP, SHOT = "clip", "s01"
SECONDS = 4.0
PROBE: Json = {
    "duration_s": SECONDS,
    "frames": 96,
    "width": 72,
    "height": 128,
    "fps": 24.0,
    "has_audio": False,
    "video_codec": "h264",
}


def key_plan() -> Json:
    """A plan of one request, the opening shot of the piece, so its takes are candidates."""
    return {
        "contract_version": "0.9.0",
        "plan_id": PLAN_ID,
        "project": "chain",
        "requests": [
            {
                "id": STEP,
                "kind": "video",
                "endpoint": "bytedance/seedance-2.5/text-to-video",
                "input": {"prompt": "A paper boat drifts across a puddle.", "duration": "4"},
                "key": "opening",
                "links": {"shot_id": SHOT},
            }
        ],
    }


def skeleton_of_one_shot() -> Json:
    """The generated skeleton example cut down to its first shot, for the plan above."""
    skeleton = example_skeleton()
    first = row_of(skeleton, SHOT)
    skeleton["shots"] = [first | {"key": "opening", "audio_content": "none"}]
    skeleton["sources"] = {"package_id": "picked-clip-package", "plan_id": PLAN_ID}
    for name in ("stems", "cues", "film_folder"):
        skeleton.pop(name, None)
    return skeleton


def example_skeleton() -> Json:
    path = Path(__file__).resolve().parents[2] / "contracts" / "assembly-manifest" / "examples"
    return load(path / "generated-skeleton.json")


@dataclass(frozen=True)
class Take:
    tool_use_id: str
    path: Path
    sha256: str


class Shoot:
    """Files the calls the hooks would file, in falkit's own ledger under the workshop's home."""

    def __init__(self, workshop: Workshop, home: Path, media: Media, plan: Path) -> None:
        self._workshop, self._media, self._plan = workshop, media, plan
        self._home = home
        folder = data_home({"HOME": str(home)})
        folder.mkdir(parents=True, exist_ok=True)
        moments = iter(range(10_000))
        began = time.time() - 3600
        self.ledger = Ledger(folder, clock=lambda: began + 5 * next(moments))

    def take(self, n: int) -> Take:
        """The next take as `plan next --step` offers it, fetched, verified and passed."""
        offered = self._workshop.suite.falkit("plan", "next", self._plan, "--step", STEP, "--json")
        request = json.loads(offered.succeeded().out)["request"]
        endpoint, sent = request["endpoint"], request["input"]
        call = f"toolu_pick_{n}"
        path = self._media.make(self._home / "takes" / f"{STEP}-t{n}.mov", SECONDS, sound=False)
        take = Take(call, path, sha256_of(path))
        url = f"https://v3.fal.media/files/{path.name}"
        file = {
            "path": str(path),
            "name": path.name,
            "bytes": path.stat().st_size,
            "sha256": take.sha256,
            "url": url,
            "probe": PROBE,
        }
        with self.ledger.locked() as session:
            session.append(
                "reserved",
                tool_use_id=call,
                tool="submit_job",
                endpoint=endpoint,
                input_sha256=input_sha256(sent),
                usd_reserved=1.0,
                marker=read_marker(sent),
            )
            session.append("pending", tool_use_id=call, request_id=f"req-{n}")
            session.append("completed", tool_use_id=call, urls=[{"path": "out", "url": url}])
            session.append("fetched", tool_use_id=call, files=[file])
            session.append("verified", tool_use_id=call, usd_charged=1.0)
            session.append("reviewed", tool_use_id=call, file_sha256=take.sha256, verdict="pass")
        return take

    def pick(self, named: Take, other: Take, *, applied: bool) -> None:
        """The pick row `falkit judge pick` writes: offered by the agent, or applied by the user."""
        pick = TakePick(
            PLAN_ID,
            STEP,
            ("sheet-1", "sheet-2"),
            named.tool_use_id,
            named.sha256,
            (other.tool_use_id,),
            both_orders=True,
            applied=applied,
            why="The boat turns toward the light.",
            by="user" if applied else "agent",
        )
        with self.ledger.locked() as session:
            session.append("note", topic=PICK_TOPIC, **pick_fields(pick))

    def export(self, name: str) -> Path:
        out = self._home / "delivery" / f"ledger-{name}.json"
        self._workshop.suite.falkit("ledger", "export", "--plan", self._plan, "--out", out)
        assert out.is_file(), f"falkit wrote no export {out.name}"
        return out


@dataclass(frozen=True)
class Picked:
    """The two passed takes, and an export and a bound manifest at each stage of the pick."""

    older: Take
    newer: Take
    exports: dict[str, Json]
    bound: dict[str, Json]


@pytest.fixture(scope="module")
def picked(tmp_path_factory: pytest.TempPathFactory, media: Media) -> Picked:
    home = tmp_path_factory.mktemp("pick")
    workshop = Workshop(home, media)
    plan = workshop.save(key_plan(), "plan.json")
    skeleton = workshop.save(skeleton_of_one_shot(), "skeleton.json")
    shoot = Shoot(workshop, home, media, plan)
    older, newer = shoot.take(1), shoot.take(2)
    exports: dict[str, Json] = {}
    bound: dict[str, Json] = {}
    for stage in ("none", "offered", "applied"):
        if stage != "none":
            shoot.pick(older, newer, applied=stage == "applied")
        path = shoot.export(stage)
        exports[stage] = load(path)
        bound[stage] = load(workshop.bind(skeleton, path, name=f"bound-{stage}").manifest)
    return Picked(older, newer, exports, bound)


def kept_calls(export: Json) -> list[str]:
    return [
        entry["tool_use_id"]
        for entry in export["entries"]
        if any(file.get("kept") for file in entry.get("files", []))
    ]


class TestThePickReachesTheCut:
    def test_both_takes_are_passed_takes_of_the_key_request(self, picked: Picked) -> None:
        entries = picked.exports["none"]["entries"]

        assert [(each["step_id"], each["files"][0]["review"]["verdict"]) for each in entries] == [
            (STEP, "pass"),
            (STEP, "pass"),
        ]

    @pytest.mark.parametrize("stage", ["none", "offered"])
    def test_without_the_users_word_the_newer_passed_take_is_kept_and_bound(
        self, picked: Picked, stage: str
    ) -> None:
        shot = row_of(picked.bound[stage], SHOT)

        assert kept_calls(picked.exports[stage]) == [picked.newer.tool_use_id]
        assert (shot["attempt"], shot["sha256"]) == (2, picked.newer.sha256)

    def test_an_applied_pick_of_the_older_take_is_kept_and_bound(self, picked: Picked) -> None:
        shot = row_of(picked.bound["applied"], SHOT)

        assert kept_calls(picked.exports["applied"]) == [picked.older.tool_use_id]
        assert (shot["attempt"], shot["sha256"]) == (1, picked.older.sha256)
        assert shot["generation"]["ledger_tool_use_id"] == picked.older.tool_use_id
