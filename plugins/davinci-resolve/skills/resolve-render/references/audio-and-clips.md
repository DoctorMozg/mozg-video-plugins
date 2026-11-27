# Sound as a file, one file per clip, ranges and stills

<!-- toc:start -->

## Contents

- Sound as a file: the default route
- Audio-only renders: what was measured
- One file per clip
- A range of frames
- Stills
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux. The reel measured the sound of its cut on the master, not on a direct audio render. No script of this skill ran on Resolve. The two ffmpeg commands below ran for real on 2026-10-21 on a scratch ProRes master made by ffmpeg (2 s, 1080x1920, 30 fps, `pcm_s24le` at 48 kHz in 2 channels), not on a Resolve file. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1; `<plugin>/bin/dvr-render` makes the master.

## Sound as a file: the default route

A direct audio-only render cannot be started reliably (next section), so the sound of a cut is cut out of its master: render the master (`dvr-render.md`), then copy the PCM stream into a WAV with ffmpeg.

```bash
ls /abs/render/folder/NAME_sound.wav
ffmpeg -nostdin -n -v error -i /abs/render/folder/NAME.mov -vn -c:a copy /abs/render/folder/NAME_sound.wav
ffprobe -v error -show_entries stream=codec_name,sample_rate,channels,bits_per_raw_sample:format=duration -of default=noprint_wrappers=1 /abs/render/folder/NAME_sound.wav
```

The first line must fail with `No such file or directory`: when `NAME_sound.wav` exists, ffmpeg with `-n` prints `File 'NAME_sound.wav' already exists. Exiting.` and still exits 0 (verify-ffmpeg-no-overwrite-flag-exits-zero, observed again 2026-10-21), so the exit status proves nothing. The real run wrote 576,102 bytes, and the third line printed `codec_name=pcm_s24le`, `sample_rate=48000`, `channels=2`, `bits_per_raw_sample=24` and `duration=2.000000`, equal to the master's. Always keep `-nostdin`: without it ffmpeg reads the next lines of a list from stdin (deliver-ffmpeg-without-nostdin-eats-the-list).

Measure the loudness of that file or of the master with the recipes of `resolve-verify` (integrated loudness and true peak by `ebur128`). Two traps: a silent file reads -70 LUFS (verify-ebur128-silence-reads-minus-70), and `-map 0:a:0` fails on a file without audio (verify-ebur128-map-fails-without-audio). Resolve's masters are quiet by design (-19.3 and -18.6 LUFS in the reel), so the number is a finding, not a defect (deliver-rendered-master-is-quiet).

## Audio-only renders: what was measured

The settings are `ExportVideo` False, `ExportAudio` True, `AudioFormat` and `AudioCodec`, with a video format still selected (mov `ProRes422HQ` or mp4 `H264_NVIDIA`). `SetCurrentRenderFormatAndCodec('wav', ...)` answered False for five codec strings, `('flac', 'flac')` and `('mp3', 'mp3')` too; `GetRenderCodecs('wav')` offered no codec and `GetAudioRenderCodecs('wav')` returned `{'Linear PCM': 'lpcm'}`. `LoadRenderPreset('Audio Only')` answered True three times and changed neither format nor codec.

The matrix of one run (a timeline with one video clip and one sound clip, 2 s of stereo, one start per case):

| Container | `AudioFormat` and `AudioCodec` | Outcome                                                                |
| --------- | ------------------------------ | ---------------------------------------------------------------------- |
| mp4       | `wav` and `lpcm`               | `.wav`, `pcm_s24le` 48 kHz x2, 577,588 bytes                           |
| mov       | `wav` and `lpcm`               | The start was refused: `Ready` after 12 s, no file                     |
| mov       | `flac` and `flac`              | `.flac`, 40,657 bytes, the start frame added to the name (`_00108000`) |
| mov       | `mp3` and `mp3`                | `.mp3`, 82,560 bytes, 2.06 s                                           |
| mov       | none                           | `.mov`, 577,391 bytes: `pcm_s24le` and a data stream, no video stream  |
| mp4       | none                           | `.mp4`, 33,583 bytes: `flac` and a data stream, no video stream        |

An older run gave a `.wav` from mov and a start refused for an mp4 audio-only job (`Ready` after 40 s). Each file carried the 1 kHz test tone.

Starting such a job is not reliable (render-audio-only-start-refused). The rule that the first start after `SetCurrentTimeline` is refused and the next works held for 22 starts; then 20 starts in a row were refused with job records identical to those that had worked, and the cause was not found. The two refusals above (mp4 in the older run, mov with `wav` in the matrix run) hit different containers, and the jobs after them started. Every refusal leaves a `Ready` job in the queue that no script may remove. A possible cause is untested: auto-save holding a database transaction (render-autosave-postpones-scripted-actions, UNTESTED). Do not loop, do not build a check on it, and put `ExportVideo` back to True afterwards. A timeline that holds only an audio clip cannot be queued for a video render (`AddRenderJob` returns an empty string); audio-only jobs on it were accepted when this was measured (render-no-video-item-no-job).

## One file per clip

`SetCurrentRenderMode(0)` selects Individual clips and `SetCurrentRenderMode(1)` Single clip; the getter reads it back and also moves the UI to the Deliver page (python-reads-move-the-screen). In one run a timeline of three consecutive 30-frame video segments, rendered to mp4 `H264_NVIDIA` without sound, gave three files in mode 0 (`mode0_NAME_00000000.mp4`, `_00000030.mp4`, `_00000060.mp4`) and one file in mode 1 (`mode1_NAME.mp4`); the mode was set back to 1 afterwards. The suffixes equal both the items' start offsets on the timeline and their in-points in the source, and the run cannot tell which one Resolve uses. The queued record carries `RenderMode` and `ClipStartFrame`.

`Renderer` (`dvrkit.renders`) selects mode 1 and checks the whole-timeline range, so neither `dvr-render` nor `render_variant.py` makes a file per clip, and no script of the plugin does. Two routes, both UNTESTED as a whole: a timeline that holds only that clip (`resolve-timeline` makes it) rendered by `dvr-render`, which leaves one more timeline for the user to remove; or a hand-written probe on the calls of that run, with the record compared and every file probed. Mode 0 should persist in the project like any setting (assumed; the sweep set mode 1 back), so every later render selects mode 1 first, as `Renderer` does.

## A range of frames

The keys are `SelectAllFrames` False with `MarkIn` and `MarkOut` as absolute frames (the timeline's start frame plus the offset). The queued record shows the same marks, with `MarkOut` the last frame, one under the exclusive end (render-job-record-check). The matrix rendered three frames this way, and only as image sequences (`formats-codecs.md`). A range of a video file was never rendered on a live Resolve (UNTESTED). `dvr-render run --range IN-OUT` sends these keys, and `Renderer` accepts only a record whose marks are the whole timeline's or the range asked for. A timeline that holds only that part is the fallback. Set `SelectAllFrames` back to True afterwards; the sweep did after every case.

## Stills

- A frame of a finished master: `ffmpeg -nostdin -n -v error -ss 1 -i /abs/render/folder/NAME.mov -frames:v 1 /abs/render/folder/NAME_1s.png` wrote a PNG of 1080x1920 (22,222 bytes) from the scratch master, exit 0. It touches no Resolve page, playhead or gallery. The output must not exist beforehand, and `-n` exits 0 when it does.
- A frame from Resolve itself, graded and composited: `ExportCurrentFrameAsStill`, which needs the Edit page (every render leaves Resolve on Deliver), the playhead read back, and video under the frame, or it writes a black file. The step-by-step is in `resolve-verify` (verify-still-needs-edit-page, verify-still-takes-the-playhead-frame, verify-still-black-without-video).
- A numbered image sequence from the queue: `formats-codecs.md`.

## Not covered

- Stems, track bounces and Fairlight exports. Muting for a render is `resolve-audio`: `SetTrackEnable` on an audio track did not reach five solo renders on the free edition and was never run on Studio, while `SetClipEnabled(False)` read back False and rendered silent (audio-track-enable-ignored-by-render, UNTESTED). Read the render, not the switch.
- Any direct audio render after the 22 and 20 starts of the ledger: the table above is what worked when it started, not a promise.
- Channel layouts other than stereo, and sound longer than a few seconds: the rows are 2 s.
- A WAV cut from a real Resolve master: the ffmpeg commands ran on an ffmpeg-made file with the same stream layout, not on a file Resolve wrote.
