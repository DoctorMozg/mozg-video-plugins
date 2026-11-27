# Level the voices and set a bed

<!-- toc:start -->

## Contents

- What the script does, in order
- Constants to edit first
- The script
- Running it
- Exit statuses
- How it was checked
- Not covered

<!-- toc:end -->

`mix_levels.py` is Core Process steps 5 and 6 of `SKILL.md` for a cut whose audio items are already placed: the voices are normalised as one batch and get short fades, and the music bed is set to a fixed gain with its own fades. The script is new in this skill. Its parts have sources: the one-batch call is the reel's (True Peak, -1.5 dB, relative, every selected item got +5.80 dB, fades 2 frames on the original sound and 3 on the room tone), the read-backs are `dvrkit.audio_items`, and every number in the constants block is a placeholder to be replaced by a measured one. "The sweep" below is the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10).

## What the script does, in order

1. Connects to the named project, refuses the free edition and starts the dialog watchdog.
1. Finds the timeline by name and makes it the open one. `NormalizeAudioLevel` answers True and changes nothing on a timeline that is not open (`audio-active-timeline-only-keys`).
1. Refuses a normaliser mode that the timeline does not list, and a mode that never ran on 21.1.1.10 (see `references/item-properties.md`, "The normaliser").
1. Collects the clips of the voice tracks and refuses the batch when any of them is off 0 dB: whether the normaliser measures before or after an item's own gain was never run, so the batch starts level.
1. Calls the normaliser once over all of them, in relative mode. In the reel that gave every item the same gain, so the tone kept matching the noise floor inside the original clips. The independent level mode never ran.
1. Reads the gain back from every item: all equal, and not 0 dB (`shared_gain`). A batch that changed nothing is an error.
1. Sets the voice fades and reads them back. Then sets the bed items to `BED_GAIN_DB` and to a short fade-in and a longer fade-out, each read back.
1. Prints one row per audio item (start, length, volume, fades, enabled) from a fresh read, saves the project and prints the `ok:` line. The reply quotes those rows.

The script does not render, measure or limit. The render and the measurement come next (`resolve-render`, `references/measure-master.md`), and the final level belongs to `resolve-deliver`.

## Constants to edit first

| Constant                                                   | Meaning                                                       | Where the value comes from                                                                                                              |
| ---------------------------------------------------------- | ------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `PROJECT`                                                  | The only project this run may change                          | The user. The session compares it with the open project on every access                                                                 |
| `TIMELINE`                                                 | An existing timeline whose audio items are placed             | `resolve-timeline` placed them                                                                                                          |
| `VOICE_TRACKS`                                             | Audio tracks whose clips share one gain: voices and room tone | The track plan of the cut                                                                                                               |
| `BED_TRACK`                                                | The audio track of the bed                                    | The track plan of the cut                                                                                                               |
| `NORMALISE_MODE`, `NORMALISE_TARGET`                       | A peak mode with dBFS, or EBU R128 with LUFS                  | The measured sources (`SKILL.md`, step 2). The reel used True Peak at -1.5 dB                                                           |
| `VOICE_FADE_FRAMES`                                        | Fade on both ends of every voice item                         | A taste decision the user makes (SKILL.md, step 1: header `Fades`). The reel used 2 frames on the original sound and 3 on the room tone |
| `BED_GAIN_DB`, `BED_FADE_IN_FRAMES`, `BED_FADE_OUT_FRAMES` | The bed's gain and fades                                      | The measured bed. The reel's bed sat at -5 dB with fades of 0.4 s and 0.5 s, numbers for that bed only                                  |

## The script

```python
"""Levels for a placed cut: voices normalised as one batch, fades, a music bed at a set gain."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from dvrkit.audio_items import (
    Fades,
    has_volume,
    set_fades,
    set_volume,
    shared_gain,
    voice_items,
    volume_of,
)
from dvrkit.dialogs import dialog_watchdog
from dvrkit.errors import ResolveError, require
from dvrkit.session import ResolveSession
from dvrkit.track_items import clips_on

if TYPE_CHECKING:
    from DaVinciResolveScript import NormalizeAudioOptions, Resolve, Timeline, TimelineItem

PROJECT = "SandboxProject"  # the only project this run may change
TIMELINE = "dvr mix 20261019"  # an existing timeline whose audio items are already placed
VOICE_TRACKS = (1,)  # voices and room tone go in one batch, as in the reel
BED_TRACK = 2  # audio track of the music bed
# The numbers below are placeholders: they come from the measured sources (SKILL.md, step 2).
NORMALISE_MODE = "True Peak"
NORMALISE_TARGET = -3.0  # dBFS for a peak mode, LUFS for a loudness mode
VOICE_FADE_FRAMES = 2
BED_GAIN_DB = -12.0
BED_FADE_IN_FRAMES = 12
BED_FADE_OUT_FRAMES = 15
# The pairs that ran on 21.1.1.10: a peak mode takes a level, EBU R128 a loudness.
PEAK_MODES = ("Sample Peak Program", "True Peak")
LOUDNESS_MODES = ("EBU R128",)


def normalise_options(resolve: Resolve, mode: str, target: float) -> NormalizeAudioOptions:
    """Relative level mode gave every item one gain in the reel; independent never ran."""
    relative = resolve.NORMALIZE_AUDIO_SET_LEVEL_RELATIVE
    if mode in PEAK_MODES:
        return {"normalizationMode": mode, "targetLevel": target, "setLevelMode": relative}
    if mode in LOUDNESS_MODES:
        return {"normalizationMode": mode, "targetLoudness": target, "setLevelMode": relative}
    raise ResolveError(
        f"normaliser mode {mode!r} was never run; use one of {PEAK_MODES + LOUDNESS_MODES}"
    )


def require_unity(items: Sequence[TimelineItem]) -> None:
    """Whether the normaliser measures an item before or after its gain is untested, so 0 dB."""
    moved = [number for number, item in enumerate(items, 1) if not has_volume(item, 0.0)]
    if moved:
        raise ResolveError(f"voice items {moved} are not at 0 dB: reset them or use a copy")


def normalise_voices(session: ResolveSession, timeline: Timeline) -> float:
    """One call over every voice item, so that the voices keep their balance."""
    modes = timeline.GetNormalizeAudioModes()
    if NORMALISE_MODE not in modes:
        raise ResolveError(f"Resolve lists no {NORMALISE_MODE!r} mode, only {modes}")
    items = voice_items(timeline, VOICE_TRACKS)
    if not items:
        raise ResolveError(f"audio tracks {VOICE_TRACKS} hold no clips")
    require_unity(items)
    options = normalise_options(session.resolve, NORMALISE_MODE, NORMALISE_TARGET)
    require(timeline.NormalizeAudioLevel(items, options), "normalise the voice items")
    gain = shared_gain(items)  # raises when the items disagree or still read 0 dB
    origin = timeline.GetStartFrame()
    for item in items:
        what = f"voice item at {int(item.GetStart()) - origin}"
        set_fades(item, Fades.both(VOICE_FADE_FRAMES), what)
    return gain


def set_bed(timeline: Timeline) -> int:
    items = clips_on(timeline, "audio", BED_TRACK)
    if not items:
        raise ResolveError(f"audio track {BED_TRACK} holds no clips")
    for number, item in enumerate(items, 1):
        set_volume(item, BED_GAIN_DB, f"bed item {number}")
        # Two lengths on one audio item are UNTESTED (item-properties.md): the render shows it.
        set_fades(item, Fades(BED_FADE_IN_FRAMES, BED_FADE_OUT_FRAMES), f"bed item {number}")
    return len(items)


def table(timeline: Timeline) -> list[str]:
    """What every audio item reads now: the evidence the reply quotes."""
    origin = timeline.GetStartFrame()
    rows = []
    for track in range(1, timeline.GetTrackCount("audio") + 1):
        for item in clips_on(timeline, "audio", track):
            fades = item.GetFades()
            rows.append(
                f"A{track} start {int(item.GetStart()) - origin:>6} "
                f"length {int(item.GetDuration()):>5} volume {volume_of(item)} "
                f"fades {fades.get('FadeIn')}/{fades.get('FadeOut')} "
                f"enabled {item.GetClipEnabled()}"
            )
    return rows


def main() -> int:
    session = ResolveSession.connect(PROJECT)
    if not session.resolve.IsStudio():
        raise ResolveError("this plugin needs Resolve Studio")
    with dialog_watchdog(session.dialogs):
        timeline = session.require_timeline(TIMELINE)
        session.activate(timeline)  # the normaliser does nothing on a timeline that is not open
        gain = normalise_voices(session, timeline)
        beds = set_bed(timeline)
        print("\n".join(table(timeline)))
        session.save()
    print(f"ok: voices share {gain:+.2f} dB, {beds} bed item(s) at {BED_GAIN_DB:+.1f} dB")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ResolveError as error:
        cause = f" (cause: {error.__cause__!r})" if error.__cause__ else ""
        print(f"failed: {error}{cause}", file=sys.stderr)
        sys.exit(1)
```

## Running it

Save the file outside the plugin, in the working folder of the task, and edit the constants. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). Each line is its own Bash call:

```bash
dvr-doctor status            # 1: the project line, the dialog line and the backup line
dvr-backup --label audio     # 2: backs up WHATEVER project is open; compare its name first
PYTHONPATH="<plugin>/src:/opt/resolve/Developer/Scripting/Modules" timeout 300 python3 -B mix_levels.py   # 3
dvr-doctor status            # 4: the same lines again
```

The hook judges the script text before it runs, and `NormalizeAudioLevel`, `SetFades` and `SetProperties` are write-class names, so step 2 has to come first (G7). `resolve-python` has the details of the session and the guard.

## Exit statuses

| Status | Meaning                                                                              | Next                                                                                                                                 |
| ------ | ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------ |
| 0      | Done. The rows and the `ok:` line are on stdout                                      | Quote the rows, then render and measure                                                                                              |
| 1      | A `failed:` line on stderr (`ResolveError`), or a traceback from any other exception | Read the message, then the table of the items, before repeating anything. A setter that answered True may still have changed nothing |
| 86     | `dialog_watchdog` saw a dialog for 3 polls in a row and ended the script             | The write may be half done: read the table again; ask the user to dismiss the dialog                                                 |
| 124    | `timeout` ended the script after 300 s                                               | `dvr-doctor status`; never rerun in a loop                                                                                           |

## How it was checked

Checked offline on 2026-10-19, not run against Resolve:

- The imports resolve, `ruff`, `ruff format --check` and `mypy --strict` pass on a copy outside the repo.
- The real `GuardEngine` denies the run command with G7 while the backup folder holds no fresh `.drp` and lets it pass once one exists.
- 19 tests pass against the plugin's Resolve fakes (`tests/resolve_fakes`), `main()` included: the timeline is made the open one, the voices share one gain, the bed is set, the project is saved, and the free edition, a missing timeline and another open project stop the run before any change. Each of 11 deliberate breaks of the script (mode check, level check, relative mode, the gain read-back, the fade read-back, swapped bed fades, the activation, the voice fades, the bed gain, the save, a loudness mode that never ran) made a test fail.
- The fakes model what the sweep measured: the normaliser changes items only on the open timeline, and a fade that was answered True can still be unstored. They prove the logic of the script, not the behaviour of Resolve.

## Not covered

UNTESTED unless a measurement says otherwise:

- The first run on a real timeline. The normaliser call, `SetFades` on audio items and `SetProperties` all ran on Studio, but this combination did not.
- A batch whose items start at different gains, and every normaliser mode other than Sample Peak Program, True Peak and EBU R128. The relative level mode was passed explicitly with True Peak only (the reel); the sweep ran the other two with the key omitted, on one item.
- Fades on audio items beyond 9 frames in the sweep; the reel set 2 and 3 frames on Studio.
- The dialogue leveler and voice isolation: not in this script (`references/item-properties.md`).
- Ducking: done offline in `references/duck-bed.md`, because the API has no ducker and no gain keyframes.
- Muting a track. The script mutes nothing.

Hand-offs: placing the audio items, `resolve-timeline`. Rendering the master, `resolve-render`. Proof of the numbers, `resolve-verify`. Final loudness and limiter, `resolve-deliver`.
