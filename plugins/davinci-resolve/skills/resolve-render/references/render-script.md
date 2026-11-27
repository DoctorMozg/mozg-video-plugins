# H.264, H.265 or DNxHR HQ of a whole timeline

<!-- toc:start -->

## Contents

- The script
- What it does, in order
- Running it
- Reading the result
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux. The Resolve calls behind the script ran live, one by one. The deliver matrix of 2026-10-17 rendered 2 s of 1080x1920 at 30 fps to `H264_NVIDIA`, `H265_NVIDIA` and `DNxHRHQ` and ffprobe named the streams (`references/formats-codecs.md` has the table). Another run read the queued record of an H.264 job: `VideoCodec` 'H.264 NVIDIA', `AudioCodec` 'flac'. The reel build (2026-10-18) ran the same queue, record and start sequence for its ProRes masters.

The script strings those calls together for one render and was not run on Resolve. Checked offline on 2026-10-21: it imports with only `<plugin>/src` on the path, `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and 43 tests against the plugin's in-memory fakes pass (the tests are not shipped; each of twelve injected defects failed at least one of them). The file read-back (`summary`, `file_problems`) also ran on real ffprobe facts of tiny ffmpeg files, and the result lines under 'Reading the result' come from those runs. The plugin's guard scanner finds no rule violation and lists no write call, because the writes sit inside `dvrkit.renders`, which it trusts. The real guard engine let the run command through with an empty backup folder and with a fresh `.drp` in it, so the hook cannot ask for the backup: the script asks for it itself, before it connects.

## The script

Save as `render_variant.py`. One render of the whole timeline per run. The arguments are the project, the timeline, the recipe (`h264`, `h265` or `dnxhr-hq`), the file name without extension and an existing folder, plus an optional `--timeout`. `RECIPES` holds what each format was measured to give; a new format becomes a new row only after its file was probed (`references/formats-codecs.md`).

```python
"""Renders a whole timeline to H.264, H.265 or DNxHR HQ and reads the file back."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from dvrkit.backup_gate import BackupGate, describe_age
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError
from dvrkit.guard_config import GuardConfig, load_config
from dvrkit.probe import MediaFacts, MediaProber
from dvrkit.render_facts import TimelineFacts
from dvrkit.render_plan import within
from dvrkit.render_reader import SessionReader
from dvrkit.renders import DEFAULT_TIMEOUT_S, NAME_PATTERN, Renderer, RenderSpec, prores_master
from dvrkit.session import ResolveSession

logger = logging.getLogger("render_variant")

MAX_TIMEOUT_S = 3600.0  # the ceiling of dvr-render run


@dataclass(frozen=True)
class Recipe:
    """A format that was rendered and probed: what Resolve is asked for, what ffprobe must read."""

    format: str
    codec: str
    extension: str
    sound_setting: str  # the AudioCodec value Resolve is given
    picture: str  # ffprobe codec_name of the picture
    sound: str  # ffprobe codec_name of the sound
    record: tuple[tuple[str, str], ...] = ()  # fields of the queued job that were read for it


# The deliver matrix rendered 2 s in each and ffprobe named the streams; only the H.264 job's
# record was read (in another run), so the others are judged by their file alone.
RECIPES: dict[str, Recipe] = {
    "h264": Recipe(
        "mp4",
        "H264_NVIDIA",
        ".mp4",
        "flac",
        "h264",
        "flac",
        (("VideoCodec", "H.264 NVIDIA"), ("AudioCodec", "flac")),
    ),
    "h265": Recipe("mp4", "H265_NVIDIA", ".mp4", "flac", "hevc", "flac"),
    "dnxhr-hq": Recipe("mov", "DNxHRHQ", ".mov", "lpcm", "dnxhd", "pcm_s24le"),
}


def spec_for(recipe: Recipe, timeline: TimelineFacts) -> RenderSpec:
    """The master's settings, so size, rate and sound do not carry over from an earlier render."""
    master = prores_master(timeline.width, timeline.height, timeline.rate)
    return RenderSpec(
        format=recipe.format,
        codec=recipe.codec,
        extension=recipe.extension,
        settings={**master.settings, "AudioCodec": recipe.sound_setting},
        record=dict(recipe.record),
    )


def file_problems(facts: MediaFacts, recipe: Recipe, timeline: TimelineFacts) -> list[str]:
    """Where the file differs from the recipe and the timeline; the settings prove nothing."""
    video, audio = facts.video, facts.audio
    problems = []
    if video is None or video.codec != recipe.picture:
        problems.append(f"the picture is {video.codec if video else None}, not {recipe.picture}")
    if audio is None or audio.codec != recipe.sound:
        problems.append(f"the sound is {audio.codec if audio else None}, not {recipe.sound}")
    if video is not None:
        wanted_size = (timeline.width, timeline.height)
        if video.display_size != wanted_size:
            problems.append(f"the picture measures {video.display_size}, not {wanted_size}")
        rate = video.r_frame_rate
        if rate is None or Fraction(rate.num, rate.den) != timeline.exact_rate:
            problems.append(f"the frame rate is {rate and rate.text}, not {timeline.exact_rate}")
    one_frame = float(1 / timeline.exact_rate)
    if facts.duration_s is None or abs(facts.duration_s - float(timeline.seconds)) > one_frame:
        problems.append(f"the file lasts {facts.duration_s} s, not {float(timeline.seconds):g} s")
    return problems


def checked_folder(text: str, config: GuardConfig) -> Path:
    """The render folder as rule G6 wants it: absolute, existing, inside a render root."""
    folder = Path(text)
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError(f"the render folder must be an existing absolute path, got {text!r}")
    if config.render_roots and not within(folder, config.render_roots):
        roots = [str(root) for root in config.render_roots]
        raise ValueError(f"{folder} is outside the render roots of the config: {roots}")
    return folder


def require_fresh_backup(config: GuardConfig) -> None:
    """The guard cannot see the writes inside dvrkit.renders, so the script asks for the backup."""
    status = BackupGate(config.backup_dir, config.backup_max_age).status()
    if status.newest is None:
        raise ResolveError(f"no project backup in {config.backup_dir}: run dvr-backup first")
    if not status.fresh:
        age, limit = describe_age(status.newest.age), describe_age(config.backup_max_age)
        raise ResolveError(f"the newest project backup is {age} old, past {limit}: run dvr-backup")
    logger.info("backup %s is fresh", status.newest.path.name)


def summary(facts: MediaFacts) -> str:
    video, audio = facts.video, facts.audio
    picture = (
        f"{video.codec} {video.pix_fmt} {video.width}x{video.height}" if video else "no picture"
    )
    rate = f"{video.r_frame_rate.value:g} fps" if video and video.r_frame_rate else "no rate"
    sound = f"{audio.codec} {audio.sample_rate} Hz {audio.channels} ch" if audio else "no sound"
    return f"{picture} {rate} {facts.duration_s} s, sound {sound}"


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", help="the saved project to render from; it must be the open one")
    parser.add_argument("timeline", help="the timeline to render whole, as Resolve shows its name")
    parser.add_argument("recipe", choices=sorted(RECIPES), help="the format to render")
    parser.add_argument("name", help="file name without extension; letters, digits, _ and -")
    parser.add_argument("folder", help="an existing folder under a Media Storage volume")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="seconds to wait")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if not NAME_PATTERN.fullmatch(args.name):
        raise ValueError(
            f"the name must be 1 to 100 letters, digits, '_' or '-', got {args.name!r}"
        )
    if not 0 < args.timeout <= MAX_TIMEOUT_S:
        raise ValueError(f"the timeout must be above 0 and at most {MAX_TIMEOUT_S:g} s")
    config = load_config()
    folder, recipe = checked_folder(args.folder, config), RECIPES[args.recipe]
    require_fresh_backup(config)
    session = ResolveSession.connect(args.project)
    with dialog_watchdog(session.dialogs):
        timeline = session.require_timeline(args.timeline)
        facts = SessionReader(session.resolve).timeline(args.timeline)
        if facts.video_items == 0:
            raise ResolveError(f"{args.timeline!r} has no clip on a video track: no job is queued")
        logger.info("rendering %r as %s into %s", args.timeline, args.recipe, folder)
        target = Renderer(session, folder, timeout_s=args.timeout).render(
            timeline, args.name, spec_for(recipe, facts)
        )
    found = MediaProber().probe(target)
    print(f"{target}: {summary(found)}")
    problems = file_problems(found, recipe, facts)
    for problem in problems:
        print(f"PROBLEM {problem}", file=sys.stderr)
    return 1 if problems else 0


def run(argv: Sequence[str] | None = None) -> int:
    """The exit status: 0 done, 1 Resolve or the file failed, 2 a bad argument."""
    try:
        return main(argv)
    except ValueError as error:
        print(f"failed: {error}", file=sys.stderr)
        return 2
    except ResolveError as error:
        cause = f" (cause: {error.__cause__!r})" if error.__cause__ else ""
        print(f"failed: {error}{cause}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(run())
```

## What it does, in order

1. Refuses a bad name (1 to 100 letters, digits, `_` or `-`) and a timeout outside 0 to 3600 s, before anything else (exit 2).
1. Reads the config once. The folder must be an existing absolute path, and inside a render root when the config lists any (guard rule G6); else exit 2.
1. Requires a fresh project backup in the config's backup folder (30 minutes by default). With none, or a stale one, it exits 1 with `run dvr-backup`, before Resolve is contacted.
1. Connects with `ResolveSession.connect(project)`: the open project must carry that name, and the name is compared again on every access.
1. Inside the dialog watchdog: finds the timeline (an absent one is an error), reads its size, rate, frames and video clips, and refuses a timeline with no video clip because Resolve queues no job for it (render-no-video-item-no-job).
1. `Renderer.render` checks the name and the folder (under a Media Storage volume as written and with symlinks followed; the file must not exist), refuses when Resolve renders already, makes the timeline current, chooses format and codec and reads them back, selects single-clip mode and reads it back, and applies the master's settings with the recipe's `AudioCodec`. It queues the job and compares the queued record with the request: timeline, folder, file name, the whole timeline as mark in and out, and for `h264` also `VideoCodec` and `AudioCodec`. It starts the job, refuses one still `Ready`, waits for `Complete` and requires a non-empty file.
1. Probes the file with ffprobe, prints one line, and judges picture codec, sound codec, displayed size, exact frame rate and length (within one frame) against the recipe and the timeline. Any difference is a `PROBLEM` line on stderr and exit 1; the file stays.

## Running it

```bash
dvr-doctor status
dvr-backup --label render
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 900 python3 -B render_variant.py "PROJECT" "TIMELINE" h264 NAME /abs/render/folder --timeout 600
dvr-doctor status
```

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1. The outer `timeout` stays above `--timeout`; without `--timeout` the script waits 300 s. `NAME` has not been used in that folder before. Exit status 0 done, 1 a `failed:` line or a `PROBLEM` line, 2 a bad argument or folder (raised before Resolve is contacted), 86 dialog watchdog, 124 timeout. A refusal by Resolve reads `failed: Resolve refused to <step>`, and Resolve never names the key it refused (render-settings-true-false-only).

## Reading the result

The success line is the target, then what ffprobe read. These come from real 2 s files made by ffmpeg and a timeline of 2 s at 30 fps, not from a render:

```text
/abs/render/folder/NAME.mp4: h264 yuv420p 1080x1920 30 fps 2.0 s, sound flac 48000 Hz 2 ch
```

A render with the wrong sound, and one with the wrong rate and length, print (exit 1 in both):

```text
/abs/render/folder/NAME.mp4: h264 yuv420p 1080x1920 30 fps 2.0 s, sound aac 48000 Hz 2 ch
PROBLEM the sound is aac, not flac
```

```text
/abs/render/folder/NAME.mp4: h264 yuv420p 1080x1920 25 fps 2.4 s, sound flac 48000 Hz 2 ch
PROBLEM the frame rate is 25/1, not 30
PROBLEM the file lasts 2.4 s, not 2 s
```

What each recipe must print, as the deliver matrix measured it for 2 s:

| Recipe     | Picture         | Sound                     | File size seen |
| ---------- | --------------- | ------------------------- | -------------- |
| `h264`     | `h264 yuv420p`  | `flac 48000 Hz 2 ch`      | 4.9 MB         |
| `h265`     | `hevc yuv420p`  | `flac 48000 Hz 2 ch`      | 2.9 MB         |
| `dnxhr-hq` | `dnxhd yuv422p` | `pcm_s24le 48000 Hz 2 ch` | 55.6 MB        |

No `PROBLEM` line means only that those five facts match. Colour tags, loudness, GOP and container layout are not judged (`resolve-verify`), and the sound is FLAC, never AAC: the AAC file is made from this one by `resolve-deliver`. The render settings stay in the project afterwards and no getter reads them, so the next render of another kind sets every key again (render-settings-persist-in-project). Leftovers: the file, and a `Ready` job when a start was refused or the record did not match; the user removes a job on the Deliver page, because `Delete*` is denied.

## Not covered

- The master's size, rate, pixel-aspect and colour-tag settings, and `AudioBitDepth` and `AudioSampleRate`, on mp4 and DNxHR jobs. The matrix set only `ExportVideo`, `ExportAudio`, `TargetDir` and `CustomName`; a refusal of any other key would show as `failed: Resolve refused to apply the render settings`. To find the key, apply them one at a time in a probe script.
- The queued record of the H.265 and DNxHR jobs, and the size and rate fields of any of the three, are not compared. Only one run read a record, for H.264. The file read-back covers size and rate.
- A partial range: `render_variant.py` demands the whole timeline; `dvr-render --range` renders a part (`dvr-render.md`).
- Restoring the project's render settings: no getter exists, so the script cannot. The sweep put back `mp4/H264_NVIDIA` with video, audio and all frames enabled.
- NVENC on another machine: the codec names belong to the NVIDIA encoders listed by `GetRenderCodecs` here. A different encoder is a different row, after its file was probed.
- Fractional frame rates: the check compares the exact fraction, and no such render was made (render-fractional-rate-master-unmeasured).
- A timeline without sound: the sound check fails it, and whether Resolve writes a stream at all is UNTESTED (render-timeline-without-sound-master).
