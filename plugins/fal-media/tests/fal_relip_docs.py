"""A take of a person saying their voice line, its lip offset kept, and a yes to a relip."""

from __future__ import annotations

from fal_judge_docs import person, shows, still
from fal_judge_rig import JudgeRig, digest_of
from fal_plan_docs import Json, request
from falkit.metrics_file import Method, record_metrics
from falkit.plan_input import REF_PREFIX

VOICE = f"{REF_PREFIX}line"
VOICE_ENDPOINT = "fal-ai/elevenlabs/tts/eleven-v3"
H3_MAX = "minimax/h3-max/image-to-video"
RELIP_YES = ("--relip", "--by", "user", "--supersede", "the person said yes to a relip")


def speaking(*, voiced: bool = True) -> tuple[Json, ...]:
    """A reference sheet, a voice line and an H3 Max take of Mara saying it, started from the
    sheet; unvoiced, the take speaks in its own sound and holds no voice input."""
    mara = person("Mara", speaks=True, voice=VOICE)
    sent: Json = {
        "prompt": "Mara says: over here.",
        "image_url": f"{REF_PREFIX}sheet",
        "prompt_expansion_mode": "balanced",
    }
    if voiced:
        sent["target_audio_url"] = VOICE
    shot = request(
        id="shot",
        endpoint=H3_MAX,
        input=sent,
        depends_on=["sheet", "line"] if voiced else ["sheet"],
        shows=shows(people=[mara]),
        links={"shot_id": "s01"},
    )
    line = request(id="line", kind="speech", endpoint=VOICE_ENDPOINT, input={"text": "Over here."})
    return still("sheet", shows=shows(people=[person()])), line, shot


def lips_stuck(rig: JudgeRig) -> None:
    """Keeps a mouth that does not follow its speech beside the take."""
    take = rig.files["shot#1"]
    reading: Json = {"readable": False, "person": "Mara", "peak": 0.09, "follows": False}
    method = [Method("face-landmarker", "test")]
    record_metrics(take, digest_of(take.read_bytes()), {"lip_offset": reading}, method)


def lips_at(rig: JudgeRig, ms: int, *, readable: bool = True) -> None:
    """Keeps a lip offset beside the take, as `falkit measure sound` does."""
    take = rig.files["shot#1"]
    reading: Json = {"readable": readable, "person": "Mara"}
    if readable:
        reading |= {"ms": ms, "peak": 0.82}
    method = [Method("face-landmarker", "test")]
    record_metrics(take, digest_of(take.read_bytes()), {"lip_offset": reading}, method)
