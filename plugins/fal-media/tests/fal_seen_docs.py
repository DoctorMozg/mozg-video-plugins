"""Saved fal answers for the tests: bodies shaped like the evidence, and a store on a fake clock."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TypeVar

from fal_ledger_docs import FakeClock, utc_day
from fal_schema_docs import openapi_document
from falkit.seen_store import Saved, SeenStorageError, SeenStore

Item = TypeVar("Item")

PRICING = "get_pricing"
SCHEMA = "get_model_schema"
MUSIC = "fal-ai/elevenlabs/music"
CLIP = "bytedance/seedance-2.5/text-to-video"
VOICE = "fal-ai/elevenlabs/tts/eleven-v3"

# Made up and long enough to be taken for secrets; none of them is a real credential.
FAL_KEY = "abcdef01-2345-6789-abcd-ef0123456789:fedcba9876543210fedcba9876543210"
BEARER = "Bearer abcdefghijklmnopqrstuvwxyz0123456789"
SIGNED_URL = "https://v3.fal.media/files/zebra/clip.mp4?X-Goog-Signature=0123456789abcdef0123"
HEADER = "Authorization: Key sk-test-0123456789"

# Each text that carries a credential, with the part of it that no file may hold.
SECRETS = {
    "fal key": (FAL_KEY, FAL_KEY),
    "bearer token": (BEARER, "abcdefghijklmnopqrstuvwxyz0123456789"),
    "authorization header": (HEADER, "sk-test-0123456789"),
    "signed address": (SIGNED_URL, "0123456789abcdef0123"),
}


def price_row(
    endpoint: str, unit_price: object, unit: object, currency: object = "USD"
) -> dict[str, object]:
    """One row of a pricing answer, in the fields of the REST page and of an earlier client."""
    return {"endpoint_id": endpoint, "unit_price": unit_price, "unit": unit, "currency": currency}


def pricing_body(*rows: dict[str, object]) -> dict[str, object]:
    """A `get_pricing` answer in the envelope of the REST page, read 2026-10-25; UNTESTED as MCP."""
    return {"prices": list(rows), "next_cursor": None, "has_more": False}


def music_body(unit_price: object = 0.6) -> dict[str, object]:
    """The answer an earlier MCP client got for the music endpoint (saved 2026-10-20)."""
    return pricing_body(price_row(MUSIC, unit_price, "minutes"))


def clip_body(unit_price: object = 0.0214) -> dict[str, object]:
    """The REST row fal gave for Seedance 2.5 on 2026-10-04: a price per 1000 tokens."""
    return pricing_body(price_row(CLIP, unit_price, "1000 tokens"))


def schema_body(
    endpoint: str = CLIP, fields: Mapping[str, object] | None = None
) -> dict[str, object]:
    """A queue OpenAPI document shaped like the pinned ones; UNTESTED as an MCP answer."""
    return openapi_document(endpoint, fields)


def as_text(body: object) -> str:
    return json.dumps(body, separators=(",", ":"))


def store_on(home: Path, clock: FakeClock) -> SeenStore:
    """A store in the test home, whose days are those of UTC so no zone changes the names."""
    return SeenStore(home / "seen", clock=clock, day_of=utc_day)


Saver = Callable[..., Path]


def saver(store: SeenStore, tool: str = PRICING, endpoint: str = MUSIC) -> Saver:
    """`save` with the tool and endpoint filled in, for tests that only vary the body."""

    def save(body: object | None, **fields: str) -> Path:
        return store.save(tool, endpoint, body, **fields)

    return save


def over_time(
    save_one: Callable[[Item], Path], clock: FakeClock, items: Iterable[Item], step: float = 1.0
) -> list[Path]:
    """Saves each item in turn, the clock moving on by `step` seconds after every save."""
    paths = []
    for item in items:
        paths.append(save_one(item))
        clock.now += step
    return paths


class FlakyStore(SeenStore):
    """A store that cannot write the answers of the endpoints it is told about."""

    def __init__(self, folder: Path, clock: FakeClock, failing: frozenset[str]) -> None:
        super().__init__(folder, clock=clock, day_of=utc_day)
        self._failing = failing

    def save(
        self, tool: str, endpoint: str, body: object | None, raw: str = "", note: str = ""
    ) -> Path:
        if endpoint in self._failing:
            raise SeenStorageError(f"cannot save the answer for {endpoint}: the disk is full")
        return super().save(tool, endpoint, body, raw, note)


class SpyKeeper:
    """A capture that remembers what the hook offered it."""

    def __init__(self) -> None:
        self.offered: list[tuple[str, Mapping[str, object], object]] = []

    def keep(self, tool: str, tool_input: Mapping[str, object], response: object) -> int:
        self.offered.append((tool, tool_input, response))
        return 1


class BrokenKeeper:
    """A capture that fails every time."""

    def keep(self, tool: str, tool_input: Mapping[str, object], response: object) -> int:
        raise RuntimeError("the store is gone")


def all_text(folder: Path) -> str:
    """Every file of a folder, its name and its content, as one text."""
    return "\n".join(
        f"{path.name}\n{path.read_text(encoding='utf-8')}"
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    )


def unit_price_of(saved: Saved) -> object:
    """The first price of a kept pricing body, for a test that tells answers apart by it."""
    body = saved.body
    assert isinstance(body, dict)
    return body["prices"][0]["unit_price"]
