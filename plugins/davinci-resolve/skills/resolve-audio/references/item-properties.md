# Item audio properties

<!-- toc:start -->

## Contents

- The keys, and what each one did
- Fades, switches and tracks
- Pan, channels and track types
- Voice isolation and the dialogue leveler
- The normaliser
- Presets, and what the API lacks
- The module
- Running it
- Not covered

<!-- toc:end -->

A property that reads back is a property, not a sound. Every row below comes from the sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10, Linux) or from the phone-footage reel, except where `stub only` / `README only` says that no read-back was recorded. A default that the stub documents and that was never run with the key omitted is written `never run`.

## The keys, and what each one did

Provenance: the sweep ran the same probe twice (a 1 kHz stereo tone at -41.1 dB, items set one by one, one render, left and right level of every slot decoded from the render) and a third run for pan. Ranges come from the vendor stub (`TimelineItemProperties`).

| Key                                                                                                                   | Range                                                                                                              | What was measured                                                                                                                                                                         |
| --------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AudioVolume`                                                                                                         | -100.0 to 30.0 dB (stub only above +12)                                                                            | -6 dB gave -47.1 dB, +6 dB gave -35.1 dB, -100 dB gave silence; each read back exactly. +12 dB rendered exactly 12 dB louder with nothing limiting it (`audio-volume-above-6-db-applies`) |
| `AudioVolumeEnabled`, `AudioPanEnabled`, `AudioPitchEnabled`                                                          | true or false                                                                                                      | All three read True on items where only another key had been written, with volume 0.0, pan 0.0 and pitch 0. Writing False was never run                                                   |
| `AudioPan`                                                                                                            | -100.0 to 100.0                                                                                                    | Five values on a stereo and on a mono track; see "Pan, channels and track types"                                                                                                          |
| `AudioPitchSemiTones`                                                                                                 | -24.0 to 24.0 (stub only beyond 12)                                                                                | +12 gave 2000 Hz and -12 gave 500 Hz, level unchanged at -41.1 dB                                                                                                                         |
| `AudioPitchCents`                                                                                                     | -100.0 to 100.0 (only +100 was run)                                                                                | +100 gave 1060 Hz, one semitone up, level unchanged                                                                                                                                       |
| `AudioVoiceIsolationEnabled`                                                                                          | true or false, Active Timeline Only (stub)                                                                         | Refused off the open timeline in two runs. Never run through this key on the open timeline; the item-level state call is below                                                            |
| `AudioVoiceIsolationAmount`                                                                                           | 0 to 100 (stub only)                                                                                               | Never run as a key; amounts 50 and 100 ran through `SetVoiceIsolationState`                                                                                                               |
| `AudioDialogueLevelerEnabled`                                                                                         | true or false, Active Timeline Only (stub)                                                                         | Refused off the open timeline in two runs. Never switched on in any run: UNTESTED                                                                                                         |
| `AudioDialogueLevelerMode`, `...ReduceLoudDialogue`, `...LiftSoftDialogue`, `...BackgroundReduction`, `...OutputGain` | Mode is one of four `resolve.DIALOGUE_LEVELER_MODE_*` constants, three flags, OutputGain 0.0 to 6.0 dB (stub only) | Never run: UNTESTED                                                                                                                                                                       |

`GetProperties()` on an audio item listed the three `*Enabled` flags, volume, pan, pitch semitones and cents, then a key starting `AudioVoiceI` where the log is cut. The leveler keys appear in no recorded reading. The README says (README only for audio keys) that every key and value is validated before any is applied, so one bad key makes the call False with nothing set, and that out-of-range values are clipped. The clipping was measured on video keys only (`timeline-item-properties-clip-silently`); an out-of-range audio value was never run. The module below therefore writes one key per call and refuses a value outside the range before the call.

The timeline must be open. On an item of a timeline that was not open, `AudioVolume` answered False with nothing stored in one run and True with -3.0 stored in another, the same call with two answers and no cause found. The two flags above were refused in both runs, while the video key `Pan` answered True in both (`audio-active-timeline-only-keys`). `session.activate(timeline)` comes first, and every value is read back.

## Fades, switches and tracks

- `SetFades({"FadeIn": 9, "FadeOut": 9})` on an audio item read back 9.0/9.0 (`GetFades()` returns floats), and the render held the first and the last 100 ms at -55.4 dB against -41.1 dB in the middle.
- A fade on one end of an audio item is measured: `FadeIn` 24 with `FadeOut` 0 answered True, read back 24.0/0.0, held after `DuplicateTimeline` and a save, and rendered a 1 s fade in with no fade out (sandbox check of 2026-11-04, `audio-fades-lost-after-later-edit`).
- The edge cases ran on a video item of 30 frames, not on an audio item: 12/12 read back 12.0/12.0; `FadeIn` 100 answered False and the 12/12 stayed; `FadeIn` -5 answered False and the 12/12 stayed; `FadeIn` 2.5 with `FadeOut` 0 answered True and read 2.5/0.0. Those values were never run on an audio item: UNTESTED there. `set_fades(item, Fades(fade_in, fade_out), what)` of `dvrkit.audio_items` writes whole frames to each end and reads both back. Two different lengths, neither 0, on an audio item are a live check: the plugin's tests note them as UNTESTED, and a render shows whether they were heard.
- Item edges get a ramp of 72 samples and fades are linear over their frames (`audio-item-edge-ramp-72-samples`). The reel set 2 frames on the original sound and 3 on the room tone; that is a taste decision, not a measured need.
- Muting one item: `SetClipEnabled(False)` read back False and the item rendered silent; `AudioVolume` -100 is silent too.
- `SetTrackEnable` on an audio track was never run on Studio: the sweep switched video track 2 only. On the free edition five solo renders made with `SetTrackEnable("audio", n, False)` came out identical (an earlier Lua-bridge measurement, 2026-10-16): UNTESTED on Studio, so a track is not muted that way (`audio-track-enable-ignored-by-render`).
- Fades set early went missing once on the free edition, cause not found (`audio-fades-lost-after-later-edit`). Fades are therefore written in the last stage and read back again at its end.
- Audio crossfades: `AddTransition` accepted 'audio/Cross Fade +3 dB' and '-3 dB' and answered None for '+0 dB'. Placement belongs to `resolve-timeline`.

## Pan, channels and track types

Levels of the 1 kHz tone (-41.1 dB untouched) in the decoded render of the pan run:

| AudioPan | Stereo track, left / right | Mono track, left / right |
| -------- | -------------------------- | ------------------------ |
| -100     | -35.1 / -47.1              | -41.1 / silent           |
| -50      | -37.6 / -47.1              | -41.5 / -52.9            |
| 0        | -41.1 / -41.1              | -44.1 / -44.1            |
| 50       | -47.1 / -37.6              | -52.9 / -41.5            |
| 100      | -47.1 / -35.1              | silent / -41.1           |

On a stereo track pan is a balance of 6 dB: the near side rises, the far side falls and never goes silent (`audio-stereo-pan-is-balance`). A mono track pans for real: centre sits 3 dB under the clip on each side and a full pan silences the other side. The sweep made that case on an empty timeline by adding a mono track, deleting the stereo A1 (the sweep's own code: a skill script never calls `Delete*`) and appending five copies of the stereo clip, which landed on the new A1 (`A1 format` read `mono`). Appending to a track added with `AddTrack("audio", "mono")` by `trackIndex` was not run for pan: UNTESTED, and placement is the business of `resolve-timeline`. The sub types `mono`, `stereo`, `5.1` and `adaptive1` were accepted and `nonsense` answered False with the track count unchanged. `GetTrackSubType("audio", 1)` read `stereo`. Nothing was played through a `5.1` or `adaptive1` track.

Channels of a multichannel clip:

- A 4-channel clip imports with four mono tracks in the pool mapping, and the timeline item carries mono channel 1 only: the render played channel 1 on both sides, 500 Hz (the check "plays channels 1 and 2" failed with 500/500 Hz in another run; `audio-multichannel-default-is-channel-1`).
- Both setters accepted `{"track_mapping": {"1": {"channel_idx": [3, 4], "mute": false, "type": "stereo"}}}` as a JSON string and read it back. The pool-level `MediaPoolItem.SetAudioMapping` applied to a clip added afterwards (1500/2000 Hz) and survived save, close and reload. The item-level `TimelineItem.SetSourceAudioChannelMapping` left the render at 500/500 Hz until the project was saved and reloaded (`audio-item-channel-mapping-needs-reload`).
- At item level, text that is no JSON and an empty object answered False and left the mapping alone; channel 9 of 4 answered True and read back `[0, 0]` as stereo. The probe wrote the type strings `mono` and `stereo` and no others.
- So the mapping is set at pool level before the items exist. The import itself belongs to `resolve-media-pool`.

## Voice isolation and the dialogue leveler

- Item level: `item.SetVoiceIsolationState({"isEnabled": True, "amount": 50})` answered True, and `GetVoiceIsolationState()` read `{isEnabled False, amount 0}` before and `{isEnabled True, amount 50}` after. The timeline form `timeline.SetVoiceIsolationState(trackIndex, state)` ran once with a disabled state and read it back; switching a track on was never run: UNTESTED.
- What it did to sound (amount 100, integrated loudness of H.264 mp4 renders): pink noise alone fell from -31.8 to -62.4 LUFS (-30.6 LU). Speech with pink noise mixed in about 8 dB under the voice went from -14.2 to -15.0 LUFS (-0.8 LU), against -17.3 LUFS for the clean speech. The processed mix ends 2.3 LU above the clean speech, and loudness cannot say whether the rest is leftover noise or a level change (`audio-voice-isolation-item-state`).
- Nobody listened. Artefacts, speech quality and every amount other than 50 and 100: UNTESTED. The result is judged by a rendered measurement and a listener, never by the read-back.
- Every isolation call ran on the timeline the probe had just made current. Whether the state calls are refused on another timeline was never run.
- The dialogue leveler is UNTESTED as a whole: its flag was refused off the open timeline in two runs and was never switched on in any run, and no mode was measured. The reel did not use it. A try on a copy of the timeline (`DuplicateTimeline` carries volumes and fades, `timeline-duplicate-carries-grade`) renders a master with it and one without, and compares them per window (`references/measure-master.md`).
- Fairlight dynamics, EQ and the mixer have no scripting method (UI-ONLY); the Fairlight page opens (`OpenPage('fairlight')` answered True in two runs), and a click in it is the user's.

## The normaliser

`timeline.NormalizeAudioLevel(items, options)` with `options` a `NormalizeAudioOptions` dict: `normalizationMode` (a name from `timeline.GetNormalizeAudioModes()`), `targetLevel` (dBFS), `targetLoudness` (LKFS) and `setLevelMode` (`resolve.NORMALIZE_AUDIO_SET_LEVEL_RELATIVE` or `..._INDEPENDENT`). The units are the stub's, and the two sweep results below agree with them. The stub says nothing else about the two level modes.

- `GetNormalizeAudioModes()` listed 14 names: Sample Peak Program, True Peak, ITU-R BS.1770-1, ITU-R BS.1770-4, ATSC A/85, EBU R128, OP-59, TR-B32, AGCOM 219/09/CSP, Netflix, YouTube, Disney - 2.0, Disney - 5.1+, TencentVideo.
- Sweep run of 2026-10-17: one item on the open timeline, the mode always passed, `setLevelMode` omitted, results measured on H.264 mp4 renders. Sample Peak Program with `targetLevel` -3.0 moved the peak from -1.3 to -2.9 dBFS and the loudness from -14.5 to -16.1 LUFS. EBU R128 with `targetLoudness` -23.0 was called next, on the item the first call had changed, and gave -23.5 LUFS with a peak of -10.3 dBFS. The result lands near the target, not on it (`audio-normalize-lands-near-target`).
- Reel: one batch over the voices and the room tone, True Peak, -1.5 dB, relative. Every item got the same gain, +5.80 dB, so the tone kept matching the noise floor inside the original clips. Items normalised one by one, and the independent level mode, were never run: UNTESTED.
- The stub documents defaults (mode Sample Peak Program, level mode relative). The omitted `normalizationMode` was never run, and the omitted `setLevelMode` ran on one item only, so every call passes all of its keys. The pairs that ran are Sample Peak Program or True Peak with `targetLevel` (the reel used True Peak, relative), and EBU R128 with `targetLoudness`; every other mode was listed and never run, and the script refuses them. Relative level mode ran with True Peak only (the reel); with the other two it was never passed.
- On a timeline that is not open the call answers True and changes nothing (`audio-active-timeline-only-keys`). The gain is read back from every item afterwards. Whether the normaliser measures before or after an item's own gain was never run over several items, so the script refuses items that are not at 0 dB.

## Presets, and what the API lacks

- `GetFairlightPresets()` answered `{}` in every run, although the stub types it `list[str]`. `ApplyFairlightPresetToCurrentTimeline("missing")` answered False. No preset name was ever seen, so applying one was never run (`audio-fairlight-presets-empty`).
- No call adds a limiter, compressor, EQ, gate, ducker, sidechain, mixer bus, fader keyframe or meter. The stubs, the README and the CHANGELOG of 21.1.1.10 were searched for those names on 2026-10-19 (stub only: a search cannot prove an absence at run time). The reel reached the same conclusion and took its last 5 to 6 dB from the finishing stage (`audio-no-dynamics-eq-or-ducking-api`). Ducking is baked outside Resolve (`references/duck-bed.md`), and limiting follows the render (`resolve-deliver`).
- `PerformAudioClassification` sets the pool item's Category (Dialogue, Effect) and has no music class (`audio-classification-no-music-class`).

## The module

One function for what `dvrkit.audio_items` does not cover: item-level voice isolation. Volume, fades, pan and pitch are `set_volume`, `set_fades` and `set_audio_key` of that module; `set_audio_key(item, key, value, what)` takes `AudioPan`, `AudioPitchSemiTones` or `AudioPitchCents` within the stub's range, one key per call, and reads it back. `dvrkit.validate` supplies the checks.

```python
"""Voice isolation of one audio item, written and then read back."""

from __future__ import annotations

from typing import TYPE_CHECKING

from dvrkit.errors import ResolveError, require
from dvrkit.validate import require_text, require_whole

if TYPE_CHECKING:
    from DaVinciResolveScript import TimelineItem, VoiceIsolationState

MAX_ISOLATION = 100


def isolate_voice(item: TimelineItem, amount: int, what: str) -> None:
    """Item-level isolation, the form whose read-back was measured; the timeline must be open."""
    require_whole(amount, "amount")
    if amount > MAX_ISOLATION:
        raise ValueError(f"amount must be 0 to {MAX_ISOLATION}, got {amount}")
    label = require_text(what, "what")
    state_on: VoiceIsolationState = {"isEnabled": True, "amount": amount}
    require(item.SetVoiceIsolationState(state_on), f"switch voice isolation on for {label}")
    state = item.GetVoiceIsolationState() or {}
    if state.get("isEnabled") is not True or state.get("amount") != amount:
        raise ResolveError(
            f"{label}: isolation {amount} was not taken, the item reads {dict(state)}"
        )
```

## Running it

`<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here). The module is no script of its own: it is saved next to the script that imports it (`from audio_keys import isolate_voice`), or its function is pasted in; `set_audio_key` is imported from `dvrkit.audio_items`. Both are called after `session.activate(timeline)` with an item from `clips_on(timeline, "audio", track)`, for example `set_audio_key(item, "AudioPan", -100, "voice 1")` on a mono track, or `isolate_voice(item, 100, "voice 1")`. A refusal raises `ResolveError`, which the calling script reports as a `failed:` line with exit status 1; a value outside the range or a blank label raises `ValueError`.

The module as it stood with both functions was checked offline on 2026-10-19, not run against Resolve: `ruff`, `ruff format --check` and `mypy --strict` pass; 32 tests against the item fake of the plugin's `tests/resolve_fakes` (with a hand-added isolation state) pass, and each of 11 deliberate breaks of the code (the range check, the key check, the read-back, the tolerance made too loose and too tight, the amount limit, the amount and the enabled comparisons, the label check, and each ignored answer of the two setters) made a test fail. Each call in it ran in the sweep: `SetProperties` and `GetProperties` for pan and pitch, `SetVoiceIsolationState` and `GetVoiceIsolationState`. The combination did not. `set_audio_key` has since moved into `dvrkit.audio_items`, whose tests run in the plugin suite.

## Not covered

UNTESTED unless a measurement says otherwise:

- Writing False to `AudioVolumeEnabled`, `AudioPanEnabled` or `AudioPitchEnabled`.
- Any out-of-range audio value (the README says clipped), `AudioVolume` above +12 dB, pitch beyond 12 semitones, cents other than +100.
- The dialogue leveler, every key of it.
- Voice isolation at track level switched on, the item-level call off the open timeline, amounts other than 50 and 100, speech quality after isolation.
- Normaliser modes other than Sample Peak Program, True Peak and EBU R128; several items with different gains before the call; the stub's defaults over several items.
- `SetTrackEnable`, `SetTrackLock` and `SetTrackName` on an audio track (Studio).
- Anything played through a `5.1` or `adaptive1` track.

Hand-offs: audio items on tracks, sync and retime: `resolve-timeline`. Import and the AAC input trap: `resolve-media-pool`. Proof of a result: `resolve-verify`. The final level and the limiter: `resolve-deliver`.
