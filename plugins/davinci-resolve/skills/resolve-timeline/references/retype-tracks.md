# Retyping audio tracks

<!-- toc:start -->

## Contents

- Why a copy
- The command
- What apply does
- After apply
- The level change
- Refusals
- What is not carried
- Measured and UNTESTED

<!-- toc:end -->

Facts are for Resolve Studio 21.1.1.10 on Linux, from the sandbox check of 2026-11-04 unless a line says otherwise. Trap ids point into `traps.md`.

## Why a copy

An audio track gets its layout once, from `AddTrack("audio", subtype)`. `GetTrackSubType` reads it, and no call changes it (UI-ONLY, `timeline-no-track-subtype-setter`). A track added without a subtype reads mono, although A1 of a new timeline reads stereo (`timeline-addtrack-audio-default-mono`). A stereo clip on a mono track plays its first channel only, so the mistake is silent until a master is measured.

The only scripted way out is new tracks. New tracks take the next numbers, and every tool that finds a clip by its planned track (the conform audit, `dvr-mix`, the render's sound check) would then read the old track. So `dvr-tracks` rebuilds every audio track from the lowest one asked up, in order, after the last one, on a copy of the timeline. Once the user removes the old tracks, the numbers are the plan's again. The original timeline is never changed.

## The command

```bash
dvr-tracks plan --project NAME --timeline NAME --track A2=stereo
dvr-tracks apply --project NAME --timeline NAME --track A2=stereo [--copy NAME] [--json]
```

- `--track` takes `A<n>=mono` or `A<n>=stereo` and repeats for several tracks; a track asked twice is refused.
- `plan` connects, reads and changes nothing. It lists each track move (`A2 (mono) becomes A4 (stereo)`), each clip with its new place and level change, every refusal, and what is not carried.
- `apply` needs a backup younger than the guard's limit (`dvr-backup`) and a free name for the copy, by default the timeline's name with ` retyped`. It prints the record, or JSON with `--json`: the moves, each clip's old and new place, its file, its level change and its fades read after the save, the tracks to remove, the problems and the UNTESTED notes. No file is written.
- Exit status: 0 done; 1 `plan` found a refusal, or `apply` changed the copy and then a step failed or the audit found a problem; 2 the command could not run, and nothing was changed; 86 a dialog stays open; 130 Ctrl-C. The wrapper's limit is 600 s (`DVR_TRACKS_TIMEOUT`).

## What apply does

1. Plans on the original and stops on any refusal.
1. Checks the copy's name against the timeline list, then `DuplicateTimeline`, and opens the copy. A clashing name would open a blocking dialog (`timeline-duplicate-name-dialog`).
1. Finds each planned clip on the copy by track and start. Ids change in a duplicate (`timeline-unique-id-new-on-duplicate`), places do not.
1. Adds one track per rebuilt track, always with the subtype, and reads the count and the subtype back.
1. Appends each clip again, audio only, at the same start, from `GetSourceStartFrame` to `GetSourceEndFrame` of the old clip. On audio items both count timeline frames, end exclusive (`timeline-append-audio-range-unit`). Placement is read from the new track's item list, not from the call's answer.
1. Copies volume, pan, pitch and fades, one key per call with a read-back, and switches a clip off again where the old one was off.
1. Switches every old clip off, with a read-back, and saves.
1. Reads the fades again after the save (`audio-fades-lost-after-later-edit`), reads each new track's subtype again, and audits every old and new track: starts, lengths, gains, fades, which clips play, and no track above the last new one.

A failure after the duplicate leaves the copy part done and the original as it was; the message says so, and the copy is removed by hand.

## After apply

1. Look at the copy and listen if needed.
1. Remove the old tracks of the copy by hand: right-click the track header, Delete Track. The record names them. Deleting is the user's job; no script here calls `Delete*`.
1. Run `dvr-mix plan` again: the levels changed (see below), and the gains planned before the retype no longer fit. Then `dvr-mix apply`, and render.

`dvr-mix apply` refuses while a planned item reads switched off where the plan plays it, so a copy whose old tracks are still there cannot be mixed by mistake.

## The level change

The retype does not compensate: it names the change per clip and leaves the gains alone. The laws are those of the mix model, measured:

| Clip             | From track | To track | What changes                                                      |
| ---------------- | ---------- | -------- | ----------------------------------------------------------------- |
| mono             | mono       | stereo   | +3 dB a side                                                      |
| mono             | stereo     | mono     | -3 dB a side                                                      |
| stereo           | mono       | stereo   | both channels play, where the first played 3 dB down on each side |
| stereo           | stereo     | mono     | the first channel only, 3 dB down on each side                    |
| 3 or more        | any        | any      | the first channel only, at a level not measured                   |
| channels unknown | any        | any      | not known                                                         |

A mono clip on a stereo track plays at its own level on both sides (`audio-mono-clip-on-stereo-track`); a mono track at centre plays it 3 dB under on each side. One live run (2026-11-05) rendered the change: +3.0 dB a side for an unpanned clip, and +3.6 dB left and +3.1 dB right for a clip panned 25, where the plan said +3 dB for both; the pan law of a mono track is not modelled. The channel count comes from `ffprobe` of the pool clip's file. A clip whose track keeps its layout reads "no level change".

## Refusals

Nothing is changed while any of these stands; `plan` lists them all.

- A clip linked to another item: moving it apart from its picture is UNTESTED. Clips appended as audio only or as video only link to nothing (measured), so a conform's split takes and stems pass.
- A clip that does not play at 100 percent speed: the new clip would.
- A clip with a channel mapping of its own that differs from its pool clip's: a new item takes the pool clip's, and an item mapping is not heard before a save and reload (`audio-item-channel-mapping-needs-reload`). Set the mapping on the pool clip first.
- A clip with no pool clip, or with a fade of part of a frame.
- A transition on a track that would be rebuilt: it would be lost.
- A rebuilt track that reads neither mono nor stereo, a track that already has the asked layout, or a track the timeline lacks.
- For `apply` also: a copy name that is taken, and no fresh backup.

## What is not carried

Volume keyframes, track faders, track pan, track FX and Fairlight item FX have no scripting call (`audio-no-dynamics-eq-or-ducking-api`). The new clips start without them; whether `GetProperties` shows a keyframed volume is UNTESTED, so a timeline with hand-drawn automation is retyped by hand. Markers and the picture come along with the duplicate (`timeline-duplicate-carries-grade`).

## Measured and UNTESTED

Measured: `AddTrack` with stereo, mono, 5.1 and quad and its read-back; `DuplicateTimeline` keeping every subtype, copying volume and fades and giving new ids; source frames of audio items in timeline frames; a one-sided audio fade; `AudioVolume` up to +12 dB; the mono-on-stereo law; no links on clips appended as audio only or video only.

Measured in one live run of 2026-11-05: `dvr-tracks apply` on a copy of a timeline with two stereo clips on a mono A2, one panned, exit 0 in 1.1 s with no problem; fades, volume and pan carried, the old clips switched off, the original untouched; an item's channel mapping read the same as its pool clip's; `GetSpeed` on an audio item answered Percentage 100 and PitchCorrection True; fades of 12 and 30 frames on one audio item read back. A picture appended with its sound (no `mediaType`) returns one item, the video one; `GetLinkedItems` of it gives the audio item and that of the audio item gives it back, so the sound is reached only that way. `GetIsTrackEnabled` answers False for every track of a timeline that is not current (`timeline-track-enabled-false-when-not-current`).

UNTESTED: whether fades survive a trim or a move made by hand; scripted edits (a gain, a switch off and on, a retime, a save, an append beside the item) kept them (`audio-fades-lost-after-later-edit`).
