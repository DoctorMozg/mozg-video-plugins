# Traps: audio

Generated from `data/traps.json` by `scripts/render_traps.py`.
Edit the ledger, not this file.
Order: crash, hang, destructive, silent, quirk. UNTESTED means no Resolve build was checked.

<!-- toc:start -->

## Contents

- audio-active-timeline-only-keys: SetProperties audio keys and NormalizeAudioLevel off the open timeline
- audio-fades-lost-after-later-edit: TimelineItem.SetFades on audio items
- audio-item-channel-mapping-needs-reload: SetSourceAudioChannelMapping
- audio-multichannel-default-is-channel-1: MediaPoolItem.GetAudioMapping of a multichannel clip
- audio-track-enable-ignored-by-render: Timeline.SetTrackEnable on an audio track
- audio-classification-no-music-class: PerformAudioClassification
- audio-fairlight-presets-empty: GetFairlightPresets and ApplyFairlightPresetToCurrentTimeline
- audio-item-edge-ramp-72-samples: audio item edges and fades in a render
- audio-mono-clip-on-stereo-track: a mono clip on a stereo audio track
- audio-no-dynamics-eq-or-ducking-api: limiter, compressor, EQ, gate, ducker, fader automation, meter
- audio-normalize-lands-near-target: NormalizeAudioLevel
- audio-stereo-pan-is-balance: audio pan
- audio-voice-isolation-item-state: TimelineItem.SetVoiceIsolationState
- audio-volume-above-6-db-applies: SetProperties AudioVolume above +6 dB

<!-- toc:end -->

## audio-active-timeline-only-keys: SetProperties audio keys and NormalizeAudioLevel off the open timeline

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: On an item of a timeline that is not open, SetProperties answered False with nothing stored for AudioVoiceIsolationEnabled and AudioDialogueLevelerEnabled (two runs) and for AudioVolume (the earlier run only; the later one took -3.0), while the video key Pan answered True. NormalizeAudioLevel answers True and changes nothing there (phone-footage reel build).
Do: Make the timeline current before an audio key or NormalizeAudioLevel (SetCurrentTimeline, read GetCurrentTimeline back), then read the value back. The leveler on an open timeline was never run.
Evidence: sandbox sweep of 2026-10-17, SetProperties on an item of a non-current timeline: AudioVolume, AudioVoiceIsolationEnabled, AudioDialogueLevelerEnabled False, stored None; video Pan True, stored 50.0; sandbox sweep of 2026-10-17, same probe: AudioVoiceIsolationEnabled and AudioDialogueLevelerEnabled False, stored None; video Pan True; AudioVolume True, stored -3.0 (cause not found); phone-footage reel build, sound stage: NormalizeAudioLevel is silently a no-op on a timeline that is not open; the stage activates the timeline and reads the gain back (+5.80 dB); vendor README and stubs 21.1.1.10, read 2026-10-19: Active Timeline Only tag on the leveler keys and on voice isolation (stub only)

## audio-fades-lost-after-later-edit: TimelineItem.SetFades on audio items

Severity: silent. Status: UNTESTED.
Happens: On the free edition SetFades stuck in a live session and survived a save and a project switch, yet the fades set on the ambience items by an early stage were gone at the end; no cause was found. On Studio an audio item read back its 9/9 fades within a run.
Do: Set fades in the last stage, read them back, and read them again just before the render.
Evidence: first Lua version of the phone-footage reel build: fades set by the cut script on the ambience items were gone at the end, cause not found; the mix script sets them again and reads them back; sandbox sweep of 2026-10-17, two runs: SetFades 9/9 on an audio item read back 9.0/9.0 (12/12 on a video item read 12.0/12.0); sandbox check of 2026-11-04: SetFades FadeIn 24, FadeOut 0 on an audio item returned True, read back 24.0 and 0.0, held after DuplicateTimeline and a save, and rendered a 1 s fade in with no fade out; the loss was not reproduced; sandbox check of 2026-11-05: fades 24/24 and 12/30 read back after a gain change, SetClipEnabled off and on, SetSpeed, appends beside them and a save, and rendered linear; a trim or a move by hand was not tried, no call makes one

## audio-item-channel-mapping-needs-reload: SetSourceAudioChannelMapping

Severity: silent. Status: WORKAROUND. Builds: 21.1.1.10 confirmed.
Happens: Item-level SetSourceAudioChannelMapping reads back at once but is not heard in a render until the project is saved and reloaded. Pool-level SetAudioMapping applies at once to items added afterwards. Channel numbers beyond the clip's count are accepted and stored as silence.
Do: Map at pool level before adding items. After an item-level change save and reload, then measure a render.
Evidence: sandbox sweep of 2026-10-17: item-level mapping [3,4] read back, the render still played 500/500 Hz; after save, close and reload it played 1500/2000 Hz; sandbox sweep of 2026-10-17: pool-level SetAudioMapping [3,4] read back, a clip added afterwards played 1500/2000 Hz, and the mapping survived reload; sandbox sweep of 2026-10-17: channel 9 of a 4-channel clip answered True and read back [0,0]; invalid JSON and an empty object answered False; sandbox sweep of 2026-10-17: audio

## audio-multichannel-default-is-channel-1: MediaPoolItem.GetAudioMapping of a multichannel clip

Severity: silent. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A 4-channel clip imports as an item that carries mono channel 1 only, so a render plays channel 1 on both sides (500 Hz on each side in the test), not channels 1 and 2.
Do: Read GetAudioMapping() after the import of a multichannel clip, and set the wanted channels at pool level before adding items.
Evidence: sandbox sweep of 2026-10-17: 4-channel clip, item mapping as imported held mono channel 1 only; the render played 500 Hz on both sides; sandbox sweep of 2026-10-17: same import; the check that the default plays channels 1 and 2 failed with 500/500 Hz

## audio-track-enable-ignored-by-render: Timeline.SetTrackEnable on an audio track

Severity: silent. Status: UNTESTED.
Happens: On the free edition five solo renders made with SetTrackEnable('audio', n, False) came out identical, so the switch did not reach the render. Studio was never run on an audio track: the sweep switched video track 2 only.
Do: Mute an item with SetClipEnabled(False), measured silent on Studio, or set AudioVolume to -100; read the render, not the switch.
Evidence: first Lua version of the phone-footage reel build: five solo renders by SetTrackEnable('audio', n, false) were identical (free edition 21.1.1.10, 2026-10-16); sandbox sweep of 2026-10-17: SetTrackEnable ran on video track 2 only; in another run SetClipEnabled(False) on an audio item read back False and rendered silent

## audio-classification-no-music-class: PerformAudioClassification

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: PerformAudioClassification sets the clip property Category (dialogue, effect), and no music class was recognised.
Do: Do not use it to find music. Classify by file or by the plan.
Evidence: sandbox sweep of 2026-10-17: speech and AI

## audio-fairlight-presets-empty: GetFairlightPresets and ApplyFairlightPresetToCurrentTimeline

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: GetFairlightPresets() answered {} in every run although the stub types it as list[str]. ApplyFairlightPresetToCurrentTimeline with a name that does not exist answered False. No preset name was ever seen, so applying one was never run.
Do: Do not plan a mix on Fairlight presets. Call GetFairlightPresets() first; an empty answer means nothing can be applied.
Evidence: sandbox sweep of 2026-10-17, four runs: GetFairlightPresets() answered {}; sandbox sweep of 2026-10-17: ApplyFairlightPresetToCurrentTimeline('missing') answered False; stubs 21.1.1.10: GetFairlightPresets typed list[str] (stub only)

## audio-item-edge-ramp-72-samples: audio item edges and fades in a render

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Every audio item edge gets a ramp of 72 samples in the render, fades are linear over their frames, and an effect plays to the end of its file.
Do: Do not add a fade only to hide a click; measure the step at the cut in the rendered master.
Evidence: phone-footage reel build, sound: facts about Resolve's audio render measured on this install: 72-sample ramps at item edges, linear fades over 2 and 3 frames; sandbox check of 2026-11-04: at a butt cut between two items on one stereo track the master falls linearly to zero over the 72 samples before the cut and rises linearly over the 72 after it; a 24-frame fade in rendered linear in amplitude

## audio-mono-clip-on-stereo-track: a mono clip on a stereo audio track

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: A mono file placed on a stereo track plays the same signal on both channels at the clip level, with no pan law, while a mono track at centre sits 3 dB under the clip on each side. A stereo file on a new stereo track keeps its left and right as they are in the file.
Do: Expect a mono voice on a stereo track to read 3 dB hotter per side than on a mono track at centre, and measure the master before a loudness target is judged.
Evidence: sandbox check of 2026-11-04: 275 Hz mono tone at -20 dBFS peak on a stereo track rendered -20.0 left and -20.0 right; a stereo tone at -20 and -32 rendered -20.0 and -32.0

## audio-no-dynamics-eq-or-ducking-api: limiter, compressor, EQ, gate, ducker, fader automation, meter

Severity: quirk. Status: UI-ONLY. Builds: 21.1.1.10 confirmed.
Happens: The scripting API has no call for a limiter, compressor, EQ, gate, ducking, sidechain, mixer bus, fader keyframe or loudness meter. It offers item volume, pan, pitch, fades, voice isolation, the dialogue leveler, NormalizeAudioLevel, channel mapping and Fairlight presets.
Do: Bake gain curves into a new audio file outside Resolve, finish with gain then limiter in ffmpeg after the render, and ask the user to click for Fairlight dynamics.
Evidence: stubs, README and CHANGELOG 21.1.1.10 searched 2026-10-19 for limiter, compressor, EQ, gate, duck, sidechain, bus, meter, keyframe: no method; phone-footage reel build, sound: no call adds a limiter or compressor; the last 5 to 6 dB come from the finishing stage of its delivery script

## audio-normalize-lands-near-target: NormalizeAudioLevel

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: NormalizeAudioLevel lands close to its target but not on it: peak -2.9 dBFS for -3.0, and -23.5 LUFS for EBU R128 -23.0.
Do: Measure the rendered file, and trim with a volume change when the target is a contract.
Evidence: sandbox sweep of 2026-10-17: Sample Peak Program targetLevel -3.0 moved the peak from -1.3 to -2.9 dBFS; EBU R128 targetLoudness -23.0 moved -14.5 LUFS to -23.5 LUFS (mp4 renders); sandbox sweep of 2026-10-17: audio

## audio-stereo-pan-is-balance: audio pan

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Pan on a stereo track is a balance of 6 dB: at -100 the left side rises 6 dB, the right falls 6 dB and stays audible. Only a mono track pans for real: at -100 the right side is silent, and centre sits 3 dB under the clip on each side.
Do: Use a mono track (AddTrack audio mono) for a hard pan and measure the render; expect -3 dB per side at centre on that track.
Evidence: sandbox sweep of 2026-10-17, 1 kHz tone at -41.1 dB: stereo track pan -100 gave left -35.1, right -47.1; pan 0 gave -41.1 both; pan +100 gave left -47.1, right -35.1; sandbox sweep of 2026-10-17, mono track: pan -100 gave left -41.1, right silent; pan 0 gave -44.1 both; pan +100 gave left silent, right -41.1; pan -50 gave -41.5 and -52.9; sandbox sweep of 2026-10-17, two runs: stereo pan +50 gave left -47.1, right -37.6; sandbox sweep of 2026-10-17: audio

## audio-voice-isolation-item-state: TimelineItem.SetVoiceIsolationState

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: Item SetVoiceIsolationState({isEnabled: True, amount: 50}) reads back as set. At amount 100 pink noise alone fell from -31.8 to -62.4 LUFS; speech with noise 8 dB below went from -14.2 to -15.0 LUFS, against -17.3 for the clean speech. Track-level enabling was never run; nobody listened.
Do: Set it per item on the open timeline and read GetVoiceIsolationState back. Judge by a rendered measurement and a listener: loudness cannot say whether the speech is clean.
Evidence: sandbox sweep of 2026-10-17: item voice isolation read {isEnabled False, amount 0}, then {isEnabled True, amount 50}; the track-level call ran with a disabled state only; sandbox sweep of 2026-10-17: amount 100, integrated loudness of H.264 mp4 renders: pink noise -31.8 to -62.4 LUFS, speech in noise -14.2 to -15.0 LUFS, clean speech -17.3 LUFS

## audio-volume-above-6-db-applies: SetProperties AudioVolume above +6 dB

Severity: quirk. Status: QUIRK. Builds: 21.1.1.10 confirmed.
Happens: AudioVolume 12 on an item of the open timeline returned True, read back 12.0 and rendered exactly 12 dB louder on both channels; nothing limits the result.
Do: A mix model may take the item volume as an exact gain up to +12 dB; check the master's peak afterwards, since a loud item can clip the bus.
Evidence: sandbox check of 2026-11-04: stereo tone at -20 and -32 dBFS peak rendered -8.0 and -20.0 with AudioVolume 12
