"""The scene's `effects`: camera shake, haze by depth and film grain, each a pure function of t."""

from __future__ import annotations

from collections.abc import Sequence

from animkit.scene_model import (
    CAMERA,
    MAX_SHAKE,
    Effects,
    Grain,
    Haze,
    Part,
    SceneError,
    Shake,
    Track,
    mapping,
    number,
    only,
)

# The amplitude can overshoot its keys on a back-out or spring ease; the cover scale allows for it.
OVERSHOOT = 1.1
MAX_SPEED = 20.0
MAX_GRAIN = 0.5
MAX_SEED = 2**31 - 1


class EffectsReader:
    """Checks the `effects` object against the scene it belongs to."""

    def parse(
        self,
        data: object,
        background: str | None,
        parts: Sequence[Part],
        tracks: Sequence[Track],
    ) -> Effects:
        top = mapping(data, "effects")
        only(top, "effects", {"shake", "haze", "grain"})
        shaking = [t for t in tracks if t.part == CAMERA and t.prop == "shake"]
        shake = None
        if "shake" in top or shaking:
            shake = self._shake(top.get("shake", {}), shaking)
        haze = None if "haze" not in top else self._haze(top["haze"], parts)
        grain = None if "grain" not in top else self._grain(top["grain"], background)
        return Effects(shake, haze, grain)

    @staticmethod
    def _shake(data: object, shaking: Sequence[Track]) -> Shake:
        entry = mapping(data, "effects.shake")
        only(entry, "effects.shake", {"speed", "seed"})
        speed = number(entry.get("speed", 6.0), "effects.shake.speed")
        if not 0 < speed <= MAX_SPEED:
            raise SceneError(f"effects.shake.speed must be above 0 and at most {MAX_SPEED:g} Hz")
        peak = max((abs(float(k.v)) for t in shaking for k in t.keys), default=0.0)
        return Shake(
            speed,
            _seed(entry, "effects.shake"),
            round(min(peak * OVERSHOOT, MAX_SHAKE * OVERSHOOT), 3),
        )

    @staticmethod
    def _haze(data: object, parts: Sequence[Part]) -> Haze:
        entry = mapping(data, "effects.haze")
        only(entry, "effects.haze", {"color", "amount"})
        amount = number(entry.get("amount"), "effects.haze.amount")
        if not 0 < amount <= 1:
            raise SceneError(f"effects.haze.amount must be above 0 and at most 1, got {amount:g}")
        color = entry.get("color")
        if not isinstance(color, str) or not _is_colour(color):
            raise SceneError(f"effects.haze.color must be a colour such as #c8d4e0, got {color!r}")
        if not any(part.depth is not None for part in parts):
            raise SceneError("effects.haze tints layers by their depth, but no part has a depth")
        return Haze(color, amount)

    @staticmethod
    def _grain(data: object, background: str | None) -> Grain:
        entry = mapping(data, "effects.grain")
        only(entry, "effects.grain", {"amount", "seed"})
        if background is None:
            raise SceneError(
                "effects.grain needs a background: a layer to composite gets its grain in the edit"
            )
        amount = number(entry.get("amount"), "effects.grain.amount")
        if not 0 < amount <= MAX_GRAIN:
            raise SceneError(f"effects.grain.amount must be above 0 and at most {MAX_GRAIN:g}")
        return Grain(amount, _seed(entry, "effects.grain"))


def _seed(entry: dict[str, object], where: str) -> int:
    seed = entry.get("seed", 1)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
        raise SceneError(f"{where}.seed must be a whole number 0 to {MAX_SEED}, got {seed!r}")
    return seed


def _is_colour(value: str) -> bool:
    return (
        len(value) == 7
        and value[0] == "#"
        and all(c in "0123456789abcdefABCDEF" for c in value[1:])
    )
