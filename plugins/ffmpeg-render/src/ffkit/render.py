"""Runs the render: names the outputs without overwriting anything, writes the filtergraph to a
file, runs ffmpeg under a time limit, and gives the files their names only when whole."""

from __future__ import annotations

import logging
import os
import re
import shlex
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread

from ffkit.errors import RenderError
from ffkit.fonts import FontGuard, isolated_env, last_event_end_s
from ffkit.graph import Graph
from ffkit.loudfit import AAC_ARGS, LoudnessFitter, level_stems
from ffkit.mediarun import ToolError, run_tool
from ffkit.plan import LoudnessFit, RenderPlan
from ffkit.timecode import rate_text

LOG = logging.getLogger(__name__)

MASTER_SUFFIX = ".mov"
# Mezzanine choices of `--master`: the ProRes 422 HQ default, a lighter DNxHR LB, or none.
MASTERS = ("prores", "dnxhr_lb", "none")
REVIEW_SUFFIX = ".mp4"
GRAPH_SUFFIX = ".graph.txt"
RECEIPT_SUFFIX = ".receipt.json"
DEFAULT_REVIEW_CRF = 18
MAX_CRF = 51
PART = ".part"
TIMEOUT_BASE_S = 120.0
TIMEOUT_PER_FILM_SECOND_S = 12.0
STDERR_SHOWN = 1500
_FRAME_PROGRESS = re.compile(r"^frame=(\d+)\r?\n", re.MULTILINE)
COLOUR_TAGS = [
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
    "-color_range",
    "tv",
]


@dataclass(frozen=True)
class Outputs:
    """The files of one render: the master (None when not wanted), the H.264 review file and the
    graph record."""

    master: Path | None
    review: Path
    graph: Path
    master_kind: str = "prores"
    review_crf: int = DEFAULT_REVIEW_CRF

    @property
    def receipt(self) -> Path:
        return self.graph.with_name(self.graph.name.removesuffix(GRAPH_SUFFIX) + RECEIPT_SUFFIX)

    def all(self) -> tuple[Path, ...]:
        return (*(() if self.master is None else (self.master,)), self.review, self.graph)


def choose_outputs(
    folder: Path, name: str, master: str = "prores", review_crf: int = DEFAULT_REVIEW_CRF
) -> Outputs:
    """The first of `name`, `name-r2`, `name-r3`... none of whose files exists yet."""
    if not name or "/" in name:
        raise ValueError(f"name must be a plain file name, got {name!r}")
    if master not in MASTERS:
        raise ValueError(f"master must be one of {', '.join(MASTERS)}, got {master!r}")
    if not 0 <= review_crf <= MAX_CRF:
        raise ValueError(f"review_crf must be 0 to {MAX_CRF}, got {review_crf!r}")
    revision = 1
    while True:
        stem = name if revision == 1 else f"{name}-r{revision}"
        found = Outputs(
            None if master == "none" else folder / f"{stem}_master{MASTER_SUFFIX}",
            folder / f"{stem}_review{REVIEW_SUFFIX}",
            folder / f"{stem}{GRAPH_SUFFIX}",
            master,
            review_crf,
        )
        if not any(os.path.lexists(path) for path in (*found.all(), found.receipt)):
            if revision > 1:
                LOG.info("%s is taken: the render is named %s", name, stem)
            return found
        revision += 1


def series_folder(folder: Path, series_id: str | None) -> Path:
    """Where an episode's files go: a folder named for its series, so that episodes never lie loose
    beside other films; a folder of that name already in the path is used as it is."""
    if series_id is None or series_id in folder.parts:
        return folder
    if not series_id or "/" in series_id or series_id in (".", ".."):
        raise ValueError(f"series_id must be a plain folder name, got {series_id!r}")
    LOG.info("episode of series %s: files go to %s", series_id, folder / series_id)
    return folder / series_id


def timeout_for(seconds: float) -> float:
    return TIMEOUT_BASE_S + TIMEOUT_PER_FILM_SECOND_S * seconds


def build_argv(
    plan: RenderPlan,
    graph: Graph,
    script: Path,
    master: Path | None,
    review: Path,
    program: str = "ffmpeg",
    master_kind: str = "prores",
    review_crf: int = DEFAULT_REVIEW_CRF,
) -> list[str]:
    """The one ffmpeg command that writes the master (unless there is none) and the review file
    from one graph. Both are tagged bt709 limited range, which the encoders write."""
    rate = rate_text(plan.rate)
    inputs = [arg for each in graph.inputs for arg in each.argv()]
    head = [program, "-nostdin", "-hide_banner", "-v", "error", "-y", *inputs]
    head += ["-filter_complex_script", str(script)]
    common = [
        "-fps_mode",
        "cfr",
        "-r",
        rate,
        "-ar",
        str(plan.audio_rate),
        "-ac",
        "2",
        *COLOUR_TAGS,
        "-map_metadata",
        "-1",
    ]
    prores = ["-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0", "-pix_fmt", "yuv422p10le"]
    prores += ["-c:a", "pcm_s24le", "-f", "mov"]
    dnxhr = ["-c:v", "dnxhd", "-profile:v", "dnxhr_lb", "-pix_fmt", "yuv422p"]
    dnxhr += ["-c:a", "pcm_s24le", "-f", "mov"]
    x264 = ["-c:v", "libx264", "-preset", "medium", "-crf", str(review_crf), "-pix_fmt", "yuv420p"]
    x264 += [*AAC_ARGS, "-movflags", "+faststart", "-f", "mp4"]
    first = ["-map", graph.videos[0], "-map", graph.audios[0]]
    # The graph's master branch must still be mapped; without a master it goes to nothing.
    if master is None:
        first += ["-f", "null", "-"]
    else:
        codec = dnxhr if master_kind == "dnxhr_lb" else prores
        first += [*common, *codec, str(master)]
    second = ["-map", graph.videos[1], "-map", graph.audios[1]]
    return [*head, *first, *second, *common, *x264, str(review)]


def build_measure_argv(graph: Graph, script: Path, mix: Path, program: str = "ffmpeg") -> list[str]:
    """The ffmpeg command that runs the whole graph into nothing, and the sound before any gain
    into the float file `mix`; every output of the graph must be mapped or ffmpeg refuses it."""
    assert graph.mix is not None
    inputs = [arg for each in graph.inputs for arg in each.argv()]
    head = [program, "-nostdin", "-hide_banner", "-nostats", "-v", "error", "-y", *inputs]
    maps = [arg for label in (*graph.videos, *graph.audios) for arg in ("-map", label)]
    sink = ["-map", graph.mix, "-c:a", "pcm_f32le", "-f", "wav", str(mix)]
    return [*head, "-filter_complex_script", str(script), *maps, "-f", "null", "-", *sink]


def _claim(path: Path) -> None:
    """Creates `path` for this run alone; an existing file is never taken over."""
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        raise RenderError(f"{path} exists: another run may be writing it") from None
    os.close(fd)


@contextmanager
def _progress_file(report: Callable[[int], None]) -> Iterator[Path]:
    """Poll FFmpeg's progress separately from the timeout and error handling of run_tool."""
    done = Event()
    with tempfile.TemporaryDirectory(prefix="ffkit-progress-") as folder:
        path = Path(folder) / "progress.txt"

        def follow() -> None:
            seen = 0
            while True:
                finished = done.wait(0.5)
                try:
                    if path.is_file():
                        frames = _FRAME_PROGRESS.findall(path.read_text(encoding="ascii"))
                        if frames and (frame := int(frames[-1])) > seen:
                            report(frame)
                            seen = frame
                except OSError as error:
                    LOG.warning("render progress unavailable: %s", error)
                    return
                if finished:
                    return

        thread = Thread(target=follow, name="ffkit-progress", daemon=True)
        thread.start()
        try:
            yield path
        finally:
            done.set()
            thread.join()


class Renderer:
    """Writes a plan's graph next to its outputs and runs ffmpeg on it."""

    def __init__(
        self,
        program: str | None = None,
        timeout_s: float | None = None,
        progress: Callable[[int], None] | None = None,
    ) -> None:
        self._program = program or shutil.which("ffmpeg")
        self._timeout_s = timeout_s
        self._progress = progress

    @contextmanager
    def _caption_env(self, plan: RenderPlan) -> Iterator[dict[str, str] | None]:
        """The environment of an ffmpeg run that burns captions: user and desktop fonts hidden,
        and the guard has checked that every face comes from the fonts folder. None when the plan
        burns nothing."""
        burned = [each for each in (plan.captions, plan.titles) if each and each.fonts_dir]
        if not burned:
            yield None
            return
        assert self._program is not None
        with tempfile.TemporaryDirectory(prefix="ffkit-home-") as home:
            env = isolated_env(Path(home))
            for captions in burned:
                assert captions.fonts_dir is not None
                text = captions.file.read_text(encoding="utf-8-sig")
                problems = FontGuard(self._program, env).problems(
                    captions.file, captions.fonts_dir, last_event_end_s(text)
                )
                if problems:
                    raise RenderError("caption fonts: " + "; ".join(problems))
            yield env

    def render(self, plan: RenderPlan, graph: Graph, outputs: Outputs) -> Outputs:
        if self._program is None:
            raise RenderError("ffmpeg is not on the PATH of this run")
        with self._caption_env(plan) as env:
            return self._render(plan, graph, outputs, env)

    def _render(
        self,
        plan: RenderPlan,
        graph: Graph,
        outputs: Outputs,
        env: dict[str, str] | None,
    ) -> Outputs:
        assert self._program is not None
        outputs.graph.parent.mkdir(parents=True, exist_ok=True)
        claimed: list[Path] = []
        try:
            for target in outputs.all():
                if os.path.lexists(target):
                    raise RenderError(f"{target} already exists; ffkit never overwrites a file")
                _claim(self._part(target))
                claimed.append(self._part(target))
            self._part(outputs.graph).write_text(graph.script, encoding="utf-8")
            argv = build_argv(
                plan,
                graph,
                self._part(outputs.graph),
                None if outputs.master is None else self._part(outputs.master),
                self._part(outputs.review),
                self._program,
                outputs.master_kind,
                outputs.review_crf,
            )
            timeout = self._timeout_s or timeout_for(plan.seconds)
            if self._progress is None:
                self._run(argv, timeout, env)
            else:
                with _progress_file(self._progress) as progress:
                    self._run([argv[0], "-progress", str(progress), *argv[1:]], timeout, env)
            for target in outputs.all():
                self._part(target).rename(target)
        except BaseException:
            for part in claimed:
                part.unlink(missing_ok=True)
            raise
        return outputs

    def level_stems(self, plan: RenderPlan) -> RenderPlan:
        """The plan with each stem that has a loudness target brought to it by a measured gain."""
        if all(part.target_lufs is None for part in plan.parts):
            return plan
        if self._program is None:
            raise RenderError("ffmpeg is not on the PATH of this run")
        fitter = LoudnessFitter(self._program)
        return level_stems(plan, lambda part: fitter.measure_part(part, plan.audio_rate))

    def measure_loudness(self, plan: RenderPlan, graph: Graph) -> LoudnessFit:
        """The first pass: the graph run once for its ungained mix, then trial encodes of that mix
        until the encoded file is on the target."""
        if self._program is None:
            raise RenderError("ffmpeg is not on the PATH of this run")
        if plan.loudnorm is None:
            raise RenderError("the plan sets no loudness target to fit")
        with (
            self._caption_env(plan) as env,
            tempfile.TemporaryDirectory(prefix="ffkit-measure-") as folder,
        ):
            script, mix = Path(folder) / "graph.txt", Path(folder) / "mix.wav"
            script.write_text(graph.script, encoding="utf-8")
            argv = build_measure_argv(graph, script, mix, self._program)
            self._run(argv, self._timeout_s or timeout_for(plan.seconds), env)
            fit = LoudnessFitter(self._program).fit(mix, plan.loudnorm, plan.audio_rate)
        LOG.info("fitted gain %+.2f dB, limiter %.2f dBFS", fit.gain_db, fit.ceiling_db)
        return fit

    @staticmethod
    def _part(target: Path) -> Path:
        # The muxer is named with -f, so the suffix of a part file never decides it.
        return target.with_name(target.name + PART)

    @staticmethod
    def _run(argv: list[str], timeout: float, env: dict[str, str] | None = None) -> str:
        """Runs ffmpeg, in `env` when given, and returns what it wrote to stderr."""
        LOG.info("running ffmpeg with %d input(s), time limit %.0f s", argv.count("-i"), timeout)
        LOG.debug("argv: %s", shlex.join(argv))
        try:
            return run_tool(argv, timeout, env=env).stderr_text
        except ToolError as error:
            if error.kind != "exit":
                raise RenderError(str(error)) from error
            tail = error.stderr.strip()[-STDERR_SHOWN:]
            raise RenderError(f"ffmpeg failed with status {error.returncode}: {tail}") from error
