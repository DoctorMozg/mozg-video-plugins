"""Plan test builders for local media: requests with forms, the calls they make, a resolver."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from fal_plan_docs import CLIP, CLIP_A1, FROM_IMAGES, Call, Json, demo_marker, request
from fal_upload_records_docs import sha
from falkit.ledger_entry import Entry
from falkit.media_forms import MediaForm
from falkit.media_links import FetchedSource

PLATE_FORM = "@file:plate.png"
TAIL_FORM = "@tail:clip:3"
CLIP_FILE = FetchedSource(sha("clip output"), "/work/out/clip.mp4")


def ids_of(entries: Iterable[Entry]) -> list[str]:
    return [entry.tool_use_id for entry in entries]


def shot(*images: str, **changes: object) -> Json:
    """The request `shot`, a Seedance clip that takes these strings as its reference images."""
    fields: Json = {
        "id": "shot",
        "endpoint": FROM_IMAGES,
        "input": {"duration": "4", "image_urls": list(images)},
    }
    return request(**(fields | changes))


def sent_shot(*links: str, take: int = 1, name: str = "shot") -> Json:
    """What `shot` sends once its strings are addresses."""
    return {"duration": "4", "image_urls": list(links), "end_user_id": demo_marker(name, take)}


def follow(*videos: str, **changes: object) -> Json:
    """The request `next`, a Seedance clip that takes these strings as its reference videos."""
    fields: Json = {
        "id": "next",
        "endpoint": FROM_IMAGES,
        "input": {"duration": "4", "video_urls": list(videos)},
    }
    return request(**(fields | changes))


def sent_follow(*links: str, take: int = 1) -> Json:
    return {"duration": "4", "video_urls": list(links), "end_user_id": demo_marker("next", take)}


def clip_call(
    name: str = "t1",
    file: FetchedSource | None = CLIP_FILE,
    payload: Json = CLIP_A1,
    **changes: object,
) -> Call:
    """The first request, `clip`, made and fetched into a file with this path and hash."""
    fields: Json = {
        "file_path": "out" if file is None else file.path,
        "file_sha256": None if file is None else file.sha256,
    }
    return Call(name, CLIP, payload, **(fields | changes))  # type: ignore[arg-type]


class Uploads:
    """A resolver that knows the address of some forms by their text, and notes each question."""

    def __init__(self, known: Mapping[str, str]) -> None:
        self._known = known
        self.asked: list[tuple[str, dict[str, FetchedSource]]] = []

    def urls_of(self, form: MediaForm, sources: Mapping[str, FetchedSource]) -> tuple[str, ...]:
        self.asked.append((form.text, dict(sources)))
        found = self._known.get(form.text)
        return () if found is None else (found,)
