"""The camera that drew a reference frame, for a stage file: lens, pitch, roll and height, from
MoGe-2's point map (local, onnxruntime) or from the intrinsics fal's moge-3 returned.

MoGe-2 gives points in OpenCV axes (x right, y down, z forward) up to an unknown z shift and a
metric scale. The shift and the focal length come from a least-squares fit of the projection; the
floor is the plane most of the lower frame lies on (RANSAC), whose normal gives pitch and roll.
"""

from __future__ import annotations

import json
import logging
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, Protocol

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from animkit.errors import AnimError
from animkit.stage_model import FOV_RANGE, INTENTS
from animkit.weights import WeightsCache, pinned_model, weights_dir

LOG = logging.getLogger(__name__)

MODEL = "moge-2-vitl-normal"
MODEL_FILE = "model.onnx"
INPUT_WIDTH = 518
PATCH = 14
NUM_TOKENS = 1800
MASK_CUT = 0.5
SOLVE_POINTS = 20000
SHIFT_STEPS = 2000
FLOOR_ROWS = 0.4
MIN_FLOOR_POINTS = 50
FLOOR_TRIES = 400
FLOOR_TOLERANCE = 0.01
FLOOR_FACING = 0.5
# Below this share of the lower rows on one plane, the floor is a guess (ceilings, aerials).
FLOOR_SHARE = 0.3
DEFAULT_HEIGHT_M = 1.6
DEFAULT_DISTANCE_M = 8.0
DISTANCE_RANGE_M = (1.5, 40.0)
MAX_ROLL = 45.0
LEVEL_PITCH = -2.0

Floats = NDArray[np.float32]


class StageCameraError(AnimError):
    """The camera of a reference frame cannot be estimated; the message says why."""


class Network(Protocol):
    def __call__(self, image: Floats) -> tuple[Floats, Floats, float]:
        """Points [H, W, 3], mask [H, W] and the metric scale for one image [1, 3, H, W]."""
        ...


@dataclass(frozen=True)
class CameraEstimate:
    fov_y: float
    source: str
    pitch: float | None = None
    roll: float | None = None
    height_m: float | None = None
    focal_rms: float | None = None
    floor_share: float | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def horizon_row(self) -> float | None:
        """Where the horizon crosses the frame, as a share of its height from the top."""
        if self.pitch is None:
            return None
        return 0.5 + 0.5 * math.tan(math.radians(self.pitch)) / math.tan(
            math.radians(self.fov_y / 2)
        )

    def stage_camera(self, intent: str) -> dict[str, Any]:
        """A camera block for a stage file: at x = 0, looking down -z at the estimated pitch, so
        that the floor point it aims at is the origin when the pitch reaches the floor."""
        if intent not in INTENTS:
            raise StageCameraError(f"intent must be one of {', '.join(INTENTS)}, got {intent!r}")
        height = self.height_m or DEFAULT_HEIGHT_M
        pitch = self.pitch if self.pitch is not None else 0.0
        low, high = DISTANCE_RANGE_M
        if pitch < LEVEL_PITCH:
            distance = min(high, max(low, height / math.tan(math.radians(-pitch))))
        else:
            distance = DEFAULT_DISTANCE_M
        target_y = height + distance * math.tan(math.radians(pitch))
        return {
            "intent": intent,
            "fov_y": round(min(FOV_RANGE[1], max(FOV_RANGE[0], self.fov_y)), 2),
            "position": [0, round(height, 3), round(distance, 3)],
            "target": [0, round(target_y, 3), 0],
            "roll": round(max(-MAX_ROLL, min(MAX_ROLL, self.roll or 0.0)), 2),
        }

    def report(self, intent: str) -> dict[str, Any]:
        horizon = self.horizon_row()
        return {
            "camera": self.stage_camera(intent),
            "estimate": {
                "source": self.source,
                "fov_y": round(self.fov_y, 2),
                "pitch": None if self.pitch is None else round(self.pitch, 2),
                "roll": None if self.roll is None else round(self.roll, 2),
                "height_m": None if self.height_m is None else round(self.height_m, 3),
                "horizon_row": None if horizon is None else round(horizon, 4),
                "focal_rms": self.focal_rms,
                "floor_share": self.floor_share,
                "warnings": list(self.warnings),
            },
        }


def view_plane(width: int, height: int) -> tuple[Floats, Floats]:
    """Pixel centres on the view plane, normalised by the half diagonal as MoGe-2 does."""
    aspect = width / height
    span_x = aspect / math.sqrt(1 + aspect**2)
    span_y = 1 / math.sqrt(1 + aspect**2)
    u = np.linspace(-span_x * (width - 1) / width, span_x * (width - 1) / width, width)
    v = np.linspace(-span_y * (height - 1) / height, span_y * (height - 1) / height, height)
    grid_u, grid_v = np.meshgrid(u, v)
    return grid_u.astype(np.float32), grid_v.astype(np.float32)


def solve_lens(points: Floats, mask: NDArray[np.bool_]) -> tuple[float, float, float]:
    """The focal length (view-plane units), the z shift, and the fit's RMS on the view plane."""
    rows, cols = mask.shape
    grid_u, grid_v = view_plane(cols, rows)
    xy, z = points[..., :2][mask], points[..., 2][mask]
    uv = np.stack([grid_u[mask], grid_v[mask]], -1)
    if len(z) > SOLVE_POINTS:
        # A fixed seed, so the same frame always gives the same camera.
        pick = np.random.default_rng(0).choice(len(z), SOLVE_POINTS, replace=False)
        xy, z, uv = xy[pick], z[pick], uv[pick]
    low = -float(z.min()) + 1e-3
    best: tuple[float, float, float] | None = None
    for shift in np.linspace(low, low + 5 * (float(z.max()) - float(z.min())) + 1, SHIFT_STEPS):
        q = xy / (z + shift)[:, None]
        focal = float((q * uv).sum() / (q * q).sum())
        error = float(((focal * q - uv) ** 2).mean())
        if best is None or error < best[0]:
            best = (error, focal, float(shift))
    assert best is not None
    error, focal, shift = best
    return focal, shift, math.sqrt(error)


class Floor(NamedTuple):
    normal: Floats
    distance: float
    share: float


def floor_fit(points: Floats, mask: NDArray[np.bool_]) -> Floor | None:
    """The floor in the lower rows by RANSAC: its upward normal (OpenCV axes), distance from the
    camera and the share of points on it; None when those rows hold too little geometry."""
    start = int(points.shape[0] * (1 - FLOOR_ROWS))
    lower = points[start:][mask[start:]]
    if len(lower) < MIN_FLOOR_POINTS:
        return None
    rng = np.random.default_rng(0)
    if len(lower) > SOLVE_POINTS:
        lower = lower[rng.choice(len(lower), SOLVE_POINTS, replace=False)]
    tolerance = FLOOR_TOLERANCE * float(np.median(np.linalg.norm(lower, axis=1)))
    best: NDArray[np.bool_] | None = None
    for _ in range(FLOOR_TRIES):
        a, b, c = lower[rng.choice(len(lower), 3, replace=False)]
        normal = np.cross(b - a, c - a)
        length = float(np.linalg.norm(normal))
        # Chair backs, walls and table legs face sideways; only a plane facing up can be floor.
        if length < 1e-9 or abs(normal[1]) / length < FLOOR_FACING:
            continue
        near = np.abs((lower - a) @ (normal / length)) < tolerance
        if best is None or near.sum() > best.sum():
            best = near
    if best is None:
        return None
    floor = lower[best]
    centre = floor.mean(0)
    _, _, axes = np.linalg.svd(floor - centre, full_matrices=False)
    up = axes[-1] if axes[-1][1] < 0 else -axes[-1]
    return Floor(up.astype(np.float32), float(abs(centre @ up)), float(best.mean()))


def pitch_roll(normal: Floats) -> tuple[float, float]:
    """Degrees from the floor's upward normal in camera axes; pitch below 0 looks down."""
    pitch = math.degrees(math.asin(float(np.clip(normal[2], -1, 1))))
    roll = math.degrees(math.atan2(float(normal[0]), float(-normal[1])))
    return pitch, roll


def network_input(picture: Image.Image) -> Floats:
    width = INPUT_WIDTH
    height = max(PATCH, round(INPUT_WIDTH * picture.height / picture.width / PATCH) * PATCH)
    resized = picture.convert("RGB").resize((width, height), Image.Resampling.BICUBIC)
    return (np.asarray(resized, np.float32) / 255.0).transpose(2, 0, 1)[None].astype(np.float32)


class CameraEstimator:
    """The camera of reference frames from one loaded MoGe-2 network."""

    def __init__(self, network: Network) -> None:
        self._network = network

    @classmethod
    def from_cache(cls, cache: Callable[[], WeightsCache] | None = None) -> CameraEstimator:
        """Loads the pinned model from the weights cache; it is fetched only by a doctor run."""
        try:
            import onnxruntime  # optional: only depth and the stage camera need it
        except ImportError:
            raise StageCameraError(
                "onnxruntime is not installed, but animkit stage camera needs it; install it "
                f"with: {sys.executable} -m pip install onnxruntime"
            ) from None
        shelf = (cache or (lambda: WeightsCache(weights_dir())))()
        model = pinned_model(MODEL)
        looks = shelf.look(model, hashed=False)
        if any(look.state != "present" for look in looks):
            raise StageCameraError(
                f"the model {MODEL} is not in {looks[0].path.parent}; fetch it once with "
                f"`animkit doctor --fetch {MODEL}` ({model.total_bytes / 1e6:.0f} MB), or pass "
                "--intrinsics with fal moge-3's answer"
            )
        path = shelf.ensure(model) / MODEL_FILE
        session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        LOG.info("camera model %s loaded from %s", MODEL, path)

        def run(image: Floats) -> tuple[Floats, Floats, float]:
            tokens = np.array(NUM_TOKENS, np.int64)
            points, _normal, mask, scale = session.run(None, {"image": image, "num_tokens": tokens})
            return points[0], mask[0], float(np.asarray(scale).reshape(-1)[0])

        return cls(run)

    def estimate(self, picture: Image.Image) -> CameraEstimate:
        points, raw_mask, scale = self._network(network_input(picture))
        mask = (raw_mask > MASK_CUT) & np.isfinite(points).all(-1)
        if mask.sum() < 500:
            raise StageCameraError("MoGe-2 found almost no geometry in the frame")
        focal, shift, focal_rms = solve_lens(points, mask)
        aspect = mask.shape[1] / mask.shape[0]
        fov_y = 2 * math.degrees(math.atan((1 / math.sqrt(1 + aspect**2)) / focal))
        shifted = points.copy()
        shifted[..., 2] += shift
        floor = floor_fit(shifted, mask)
        if floor is None:
            LOG.warning(
                "no floor in the lower frame; only the lens is estimated (fov_y %.1f)", fov_y
            )
            return CameraEstimate(
                fov_y=fov_y,
                source=MODEL,
                focal_rms=round(focal_rms, 5),
                warnings=("no floor in the lower frame; pitch, roll and height are left level",),
            )
        pitch, roll = pitch_roll(floor.normal)
        height = floor.distance * scale
        warnings: list[str] = []
        if floor.share < FLOOR_SHARE:
            warnings.append(
                f"only {floor.share:.0%} of the lower frame lies on one floor; pitch, roll and "
                "height are unsure"
            )
        if abs(roll) > MAX_ROLL:
            warnings.append(f"roll {roll:.1f} degrees is past the stage's {MAX_ROLL:g}; clamped")
        LOG.info(
            "camera: fov_y %.1f, pitch %.1f, roll %.1f, height %.2f m", fov_y, pitch, roll, height
        )
        return CameraEstimate(
            fov_y=fov_y,
            source=MODEL,
            pitch=pitch,
            roll=roll,
            height_m=height,
            focal_rms=round(focal_rms, 5),
            floor_share=round(floor.share, 3),
            warnings=tuple(warnings),
        )

    def estimate_file(self, path: Path) -> CameraEstimate:
        try:
            with Image.open(path) as picture:
                return self.estimate(picture.convert("RGB"))
        except OSError as error:
            raise StageCameraError(f"{path} cannot be read as a picture: {error}") from error


def from_intrinsics(path: Path) -> CameraEstimate:
    """The lens from fal moge-3's answer (fov_y, or normalised intrinsics); pitch, roll and
    height stay unknown, since that answer carries no point values."""
    try:
        answer = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise StageCameraError(f"{path} cannot be read as JSON: {error}") from error
    if not isinstance(answer, dict):
        raise StageCameraError(f"{path} must hold fal moge-3's answer object")
    fov_y = answer.get("fov_y")
    if not isinstance(fov_y, int | float) or isinstance(fov_y, bool):
        matrix = answer.get("intrinsics")
        try:
            focal_y = float(matrix[1][1])  # type: ignore[index]
        except (TypeError, IndexError, ValueError):
            raise StageCameraError(
                f"{path} gives neither fov_y nor intrinsics [[fx,0,cx],[0,fy,cy],...]"
            ) from None
        if focal_y <= 0:
            raise StageCameraError(f"{path}: intrinsics fy must be above 0, got {focal_y}")
        fov_y = 2 * math.degrees(math.atan(0.5 / focal_y))
    if not 0 < fov_y < 180:
        raise StageCameraError(f"{path}: fov_y must be between 0 and 180 degrees, got {fov_y}")
    return CameraEstimate(
        fov_y=float(fov_y),
        source="fal moge-3 intrinsics",
        warnings=("pitch, roll and height are not in fal moge-3's answer; set them by eye",),
    )
