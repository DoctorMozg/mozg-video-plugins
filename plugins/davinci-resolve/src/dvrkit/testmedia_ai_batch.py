"""The ai-batch dataset: one AI batch of eight shots, seven clips, a ledger and a skeleton."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, replace

from dvrkit.manifest_bind_document import contract_version
from dvrkit.manifest_bind_ledger import contract_version as ledger_contract_version
from dvrkit.testmedia_dataset import ClipJob, Finding, IndexRow, require_clips, stamp
from dvrkit.testmedia_kinds import ClipPlan, Palette, Scale, kind_named, plan_clip
from dvrkit.testmedia_maker import MadeClip

NAME = "ai-batch"
PLAN_ID = "plan-ai-batch"
LEDGER_ID = "ledger-ai-batch"
MANIFEST_ID = "skeleton-ai-batch"
ENDPOINT = "fal-ai/test-media/video"
AD_HOC_ENDPOINT = "fal-ai/test-media/image"
TIMELINE_FPS = 24
AUDIO_RATE = 48000
COST_USD = 0.35
# The ledger states in which a generation delivered a file that is worth a charge.
CHARGED_STATES = ("fetched", "verified")

COLOUR: Finding = ("warn", "colour_untagged")
AAC: Finding = ("warn", "aac_audio")
RATE: Finding = ("warn", "audio_rate")
DRIFT: Finding = ("warn", "frame_rate_drift")
SIZE: Finding = ("warn", "size_nonstandard")
ASPECT: Finding = ("warn", "aspect_differs")
OFF_PLAN: Finding = ("fail", "frames_off_plan")
CLAIM: Finding = ("warn", "frame_count_claim")


@dataclass(frozen=True)
class Shot:
    """A planned shot of the skeleton; the optional fields are the ones bind carries over."""

    shot_id: str
    scene_id: str
    audio_content: str
    criticality: str | None = None
    fallback: str | None = None
    transition_in: str | None = None
    continuity_from: str | None = None
    note: str | None = None

    def document(self, order: int, planned_s: float) -> dict[str, object]:
        document: dict[str, object] = {
            "shot_id": self.shot_id,
            "scene_id": self.scene_id,
            "order": order,
            "origin": "generated",
            "status": "planned",
            "planned_s": planned_s,
            "audio_content": self.audio_content,
        }
        carried = {
            "criticality": self.criticality,
            "fallback": self.fallback,
            "transition_in": self.transition_in,
            "continuity_from": self.continuity_from,
            "note": self.note,
        }
        document.update({key: value for key, value in carried.items() if value is not None})
        return document


@dataclass(frozen=True)
class Take:
    """One ledger submission, the file it left if any, and what each tool should make of it."""

    shot_id: str
    attempt: int
    state: str
    status: str
    bind: str
    prepare: str
    file: str | None = None
    kind: str | None = None
    probe: tuple[Finding, ...] = ()
    role: str = ""
    error: tuple[str, str] | None = None
    # A retry looks like the same shot in another take, and must not be the same bytes.
    title: str | None = None
    palette: Palette | None = None

    def plan(self, scale: Scale) -> ClipPlan | None:
        if self.kind is None:
            return None
        kind = kind_named(self.kind)
        if self.title is not None:
            kind = replace(kind, title=self.title)
        if self.palette is not None:
            kind = replace(kind, palette=self.palette)
        return plan_clip(kind, scale)


SHOTS = (
    Shot("s01", "opening", "ambience", criticality="must"),
    Shot("s02", "opening", "ambience", transition_in="dissolve"),
    Shot(
        "s03", "opening", "ambience", criticality="should", fallback="hold", continuity_from="s02"
    ),
    Shot("s04", "middle", "none"),
    Shot("s05", "middle", "ambience", criticality="should", fallback="title"),
    Shot("s06", "middle", "ambience", note="retried after a broken download"),
    Shot("s07", "finale", "none", criticality="may", fallback="skip"),
    Shot("s08", "finale", "ambience", criticality="must", fallback="title"),
)

TAKES = (
    Take(
        "s01",
        1,
        "verified",
        "ok",
        "ok: the ledger says verified and the probe warnings go into qc",
        "AAC sound to PCM",
        file="s01.mp4",
        kind="plain-24n1",
        probe=(COLOUR, AAC),
    ),
    Take(
        "s02",
        1,
        "verified",
        "ok",
        "ok: the ledger says verified and the probe warnings go into qc",
        "AAC sound to PCM, 32 kHz resampled to 48 kHz",
        file="s02.mp4",
        kind="aac-32k-mono",
        probe=(COLOUR, AAC, RATE),
    ),
    Take(
        "s03",
        1,
        "fetched",
        "ok",
        "ok with the warning not_verified_upstream, since the ledger says fetched only",
        "AAC sound to PCM, fitted to the picture re-timed to a constant 24 fps in ProRes 422",
        file="s03.mp4",
        kind="drift",
        probe=(DRIFT, COLOUR, AAC),
    ),
    Take(
        "s04",
        1,
        "verified",
        "ok",
        "ok: the shot expects no sound and the file has none",
        "stereo silence added at 48 kHz: there is no sound stream",
        file="s04.mp4",
        kind="silent",
        probe=(COLOUR,),
    ),
    Take(
        "s05",
        1,
        "fetched",
        "ok",
        "ok with the warning not_verified_upstream, since the ledger says fetched only",
        "AAC sound to PCM",
        file="s05.mp4",
        kind="odd-size",
        probe=(SIZE, ASPECT, COLOUR, AAC),
    ),
    Take(
        "s06",
        1,
        "failed",
        "ok",
        "passed over: the ledger says failed and the probe fails the file, so attempt 2 is bound",
        "nothing: attempt 2 is the one that is used",
        file="s06_a1.mp4",
        kind="damaged",
        probe=(OFF_PLAN, COLOUR, AAC, CLAIM),
        role="First attempt of s06: the download broke off halfway.",
        error=("download_interrupted", "the connection closed before the whole file arrived"),
    ),
    Take(
        "s06",
        2,
        "verified",
        "ok",
        "ok as attempt 2: the highest attempt that is usable wins",
        "AAC sound to PCM",
        file="s06_a2.mp4",
        kind="plain-24n1",
        probe=(COLOUR, AAC),
        role="Second attempt of s06: the retry that worked.",
        title="Plain clip, second attempt",
        palette=Palette("0x1b4638", "0x4f9682"),
    ),
    Take(
        "s07",
        1,
        "refused",
        "refused",
        "refused: the ledger says refused (error kind content_policy) and there is no file",
        "nothing: there is no file",
        role="The generator refused this shot, so no file exists.",
        error=("content_policy", "the generator refused the prompt"),
    ),
    Take(
        "s08",
        1,
        "pending",
        "missing",
        "missing, not fetched yet; without the ledger the shot stays planned",
        "nothing: there is no file",
        role="The generator has not answered yet, so no file exists.",
    ),
)


def _input_hash(take: Take) -> str:
    return hashlib.sha256(f"{NAME}:{take.shot_id}:{take.attempt}".encode()).hexdigest()


def _file_entry(take: Take, clip: MadeClip) -> dict[str, object]:
    entry: dict[str, object] = {
        "path": clip.path.name,
        "name": clip.path.name,
        "bytes": clip.size,
        "sha256": clip.sha256,
    }
    # A download that broke off was never probed, so only a finished fetch carries a probe.
    if take.state in CHARGED_STATES:
        facts = clip.facts
        probe: dict[str, object] = {
            "duration_s": round(facts.seconds, 3),
            "frames": facts.frames,
            "width": facts.width,
            "height": facts.height,
            "fps": facts.fps,
            "has_audio": facts.audio is not None,
            "video_codec": facts.video_codec,
        }
        if facts.audio is not None:
            probe["audio_codec"] = facts.audio.codec
        entry["probe"] = probe
    return entry


def _ledger_entry(index: int, take: Take, made: Mapping[str, MadeClip]) -> dict[str, object]:
    charged = take.state in CHARGED_STATES
    entry: dict[str, object] = {
        "tool_use_id": f"toolu_{take.shot_id}_a{take.attempt}",
        "step_id": f"step-{take.shot_id}",
        "plan_id": PLAN_ID,
        "endpoint": ENDPOINT,
        "input_sha256": _input_hash(take),
        "attempt": take.attempt,
        "state": take.state,
        "usd_reserved": COST_USD,
        "usd_charged": COST_USD if charged else 0.0,
        "started_at": stamp(2 * index + 1),
    }
    if take.state != "refused":
        entry["request_id"] = f"req_{take.shot_id}_a{take.attempt}"
    if take.state != "pending":
        entry["ended_at"] = stamp(2 * index + 2)
    if take.file is not None:
        entry["files"] = [_file_entry(take, made[take.file])]
    if take.error is not None:
        kind, message = take.error
        entry["error"] = {"kind": kind, "message_redacted": message}
    entry["links"] = {"shot_id": take.shot_id}
    return entry


def _ad_hoc_entry(index: int) -> dict[str, object]:
    """A submission that no shot asked for, such as a reference image; bind lists it as ignored."""
    return {
        "tool_use_id": "toolu_adhoc_1",
        "endpoint": AD_HOC_ENDPOINT,
        "input_sha256": hashlib.sha256(f"{NAME}:adhoc".encode()).hexdigest(),
        "state": "verified",
        "usd_reserved": 0.04,
        "usd_charged": 0.04,
        "started_at": stamp(2 * index + 1),
        "ended_at": stamp(2 * index + 2),
    }


def ledger_document(made: Mapping[str, MadeClip]) -> dict[str, object]:
    require_clips(made, [take.file for take in TAKES if take.file is not None])
    entries = [_ledger_entry(index, take, made) for index, take in enumerate(TAKES)]
    entries.append(_ad_hoc_entry(len(TAKES)))
    return {
        "contract_version": ledger_contract_version(),
        "ledger_id": LEDGER_ID,
        "plan_id": PLAN_ID,
        "created_at": stamp(2 * len(entries) + 2),
        "entries": entries,
    }


def skeleton_document(scale: Scale) -> dict[str, object]:
    plain = plan_clip(kind_named("plain-24n1"), scale)
    width, height = plain.size
    return {
        "contract_version": contract_version(),
        "manifest_id": MANIFEST_ID,
        "created_at": stamp(0),
        "sources": {"plan_id": PLAN_ID},
        "project": {
            "name": "AI batch sample",
            "timeline_fps": TIMELINE_FPS,
            "width": width,
            "height": height,
            "audio_rate": AUDIO_RATE,
            "language": "en",
            "disclosure": {"ai_generated": True},
        },
        "shots": [shot.document(order, plain.seconds) for order, shot in enumerate(SHOTS, start=1)],
    }


class AiBatch:
    """Eight shots of one batch: what a run of the chain meets on a real generator's output."""

    name = NAME
    summary = (
        "Eight shots of an AI batch. Seven clips are on disk, a ledger tells how each generation "
        "ended and a skeleton manifest has every shot planned. Shot s06 has two attempts, s07 "
        "was refused and s08 is still pending, so those two have no clip."
    )

    def jobs(self, scale: Scale) -> list[ClipJob]:
        jobs = []
        for take in TAKES:
            plan = take.plan(scale)
            if take.file is not None and plan is not None:
                jobs.append(ClipJob(take.file, plan))
        return jobs

    def documents(self, scale: Scale, made: Mapping[str, MadeClip]) -> dict[str, object]:
        return {"ledger.json": ledger_document(made), "skeleton.json": skeleton_document(scale)}

    def rows(self, scale: Scale) -> list[IndexRow]:
        return [self._row(take, scale) for take in TAKES]

    def notes(self, scale: Scale) -> list[str]:
        plain = plan_clip(kind_named("plain-24n1"), scale)
        width, height = plain.size
        probe = (
            f"dvr-probe s01.mp4 --planned-s {plain.seconds:g} --fps {TIMELINE_FPS} "
            f"--size {width}x{height} --audio ambience"
        )
        return [
            "`s06_a1.mp4` is the one clip that is damaged on purpose. It is cut off halfway: the "
            "container opens, the picture stops early, and the card says so.",
            "`ledger.json` has ten entries: nine are linked to a shot and one, a reference image, "
            "is not. `skeleton.json` holds all eight shots as planned, with criticality, fallback "
            "and transitions on some of them for bind to carry over.",
            f"To try the probe on one clip: `{probe}`",
        ]

    @staticmethod
    def _row(take: Take, scale: Scale) -> IndexRow:
        plan = take.plan(scale)
        tests = " ".join(
            part for part in (None if plan is None else f"{plan.caption}.", take.role) if part
        )
        return IndexRow(
            shot_id=take.shot_id,
            file=take.file,
            tests=tests,
            probe=take.probe,
            shot_status=take.status,
            bind=take.bind,
            prepare=take.prepare,
            kind=take.kind,
        )
