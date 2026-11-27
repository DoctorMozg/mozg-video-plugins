"""What a take is to do, from its first frame to its last; the motion judge asks from it."""

from __future__ import annotations

from dataclasses import dataclass

from falkit.shows_reading import TEXT, held, is_flag, is_text, member, object_of, written

CAMERA_FIELDS = ("size", "angle", "movement")
MOTION_FIELDS = ("start_state", "action", "end_state", "camera", "static", "hold_required")
_FLAG = "true or false"


@dataclass(frozen=True)
class ShownCamera:
    """The camera as the package words it; a word left out is None."""

    size: str | None = None
    angle: str | None = None
    movement: str | None = None

    def __post_init__(self) -> None:
        for key in CAMERA_FIELDS:
            held(getattr(self, key), is_text, key, TEXT)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownCamera:
        body = object_of(raw, where, CAMERA_FIELDS)
        return cls(
            size=member(body, "size", where, is_text, TEXT),
            angle=member(body, "angle", where, is_text, TEXT),
            movement=member(body, "movement", where, is_text, TEXT),
        )

    def as_dict(self) -> dict[str, object]:
        return written(self, CAMERA_FIELDS)


@dataclass(frozen=True)
class ShownMotion:
    """What a take is to do; `static` is true when a pull-out or a push-in is a fault."""

    start_state: str | None = None
    action: str | None = None
    end_state: str | None = None
    camera: ShownCamera | None = None
    # Absent, the camera may move; the contract has the exporter write it only when true.
    static: bool | None = None
    # With static: False says that nothing in the cut depends on the hold; absent, it is required.
    hold_required: bool | None = None

    def __post_init__(self) -> None:
        for key in ("start_state", "action", "end_state"):
            held(getattr(self, key), is_text, key, TEXT)
        held(self.static, is_flag, "static", _FLAG)
        held(self.hold_required, is_flag, "hold_required", _FLAG)

    @classmethod
    def read(cls, raw: object, where: str) -> ShownMotion:
        body = object_of(raw, where, MOTION_FIELDS)
        return cls(
            start_state=member(body, "start_state", where, is_text, TEXT),
            action=member(body, "action", where, is_text, TEXT),
            end_state=member(body, "end_state", where, is_text, TEXT),
            camera=ShownCamera.read(body["camera"], f"{where}/camera")
            if "camera" in body
            else None,
            static=member(body, "static", where, is_flag, _FLAG),
            hold_required=member(body, "hold_required", where, is_flag, _FLAG),
        )

    def as_dict(self) -> dict[str, object]:
        found = written(self, MOTION_FIELDS)
        if self.camera is not None:
            found["camera"] = self.camera.as_dict()
        return found
