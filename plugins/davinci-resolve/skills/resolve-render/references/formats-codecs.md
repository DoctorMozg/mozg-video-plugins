# Formats and codecs on this edition

<!-- toc:start -->

## Contents

- Reading the lists
- The matrix
- Sound in video containers
- What SetRenderSettings does with keys
- Image sequences
- AV1, APV, AVI and the rest
- Not covered

<!-- toc:end -->

Provenance: sandbox sweep of 2026-10-17 (Resolve Studio 21.1.1.10) on Linux, one machine with an NVIDIA GPU (RTX 4090); the codec lists name NVIDIA encoders and differ per machine. The matrix is one run of that sweep: the same 2 s (60 frames) at 1080x1920 and 30 fps on one timeline, one job per format, each file probed with ffprobe. The settings were only `ExportVideo`, `ExportAudio`, `TargetDir` and `CustomName`, plus `ExportAlpha` for ProRes 4444 and `SelectAllFrames` False with `MarkIn` and `MarkOut` for image sequences. No script of this skill ran on Resolve. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1; the checked tools on top of these facts are `<plugin>/bin/dvr-render` (ProRes master) and `render_variant.py` (`render-script.md`).

## Reading the lists

`GetRenderFormats()` returns `{label: extension}` (for example `'Wave': 'wav'`). `GetRenderCodecs(extension)` returns `{description: codec id}`, for example `'H.264 NVIDIA': 'H264_NVIDIA'`. `SetCurrentRenderFormatAndCodec(extension, id)` takes the extension and the id, never the description (render-codecs-keyed-by-label-not-id). `GetAudioRenderCodecs(extension)` lists the sound codecs of a format. `GetCurrentRenderFormatAndCodec()` reads the choice back as `{'format': ..., 'codec': ...}`, and the codec reads blank after a preset whose codec lies outside the API's table (render-preset-blank-codec). The lists are read-only calls; run them through the session route of `resolve-python`. A script for them is not shipped.

## The matrix

Every job ended `Complete` in 0.65 to 2.28 s. The sizes are for 2 s and grow with length.

| Container and codec id                          | What ffprobe read                                        | Size and job time |
| ----------------------------------------------- | -------------------------------------------------------- | ----------------- |
| mp4 `H264_NVIDIA`                               | `h264 yuv420p`, sound `flac` 48 kHz x2                   | 4.9 MB, 0.77 s    |
| mp4 `H265_NVIDIA`                               | `hevc yuv420p`, `flac`                                   | 2.9 MB, 0.76 s    |
| mp4 `AV1YUV420_8_NVIDIA`, `AV1YUV420_10_NVIDIA` | `SetCurrentRenderFormatAndCodec` answered False for both | no job            |
| mp4 `APVYUV422_10` (label 'YUV 422 10-bit')     | a video stream ffprobe could not name, `flac`            | 34.6 MB, 1.13 s   |
| mov `ProRes422HQ`                               | `prores yuv422p10le`, `pcm_s24le` 48 kHz x2              | 54.2 MB, 0.65 s   |
| mov `ProRes4444` with `ExportAlpha` True        | `prores yuva444p12le`, `pcm_s24le`                       | 79.5 MB, 0.65 s   |
| mov `DNxHRHQ` (label 'Avid DNxHR HQ 12-bit')    | `dnxhd yuv422p`, `pcm_s24le`                             | 55.6 MB, 0.77 s   |
| mkv `FFV1YUV422_10`                             | `ffv1 yuv422p10le`, `pcm_s24le`                          | 89.7 MB, 2.28 s   |
| gif `Animated_GIF`                              | `gif bgra`, 33 fps, 0.16 s long                          | 3.1 MB, 1.13 s    |
| webp `Animated_WEBP`                            | ffprobe printed 0x0 and 0.00 s                           | 1.9 MB, 0.65 s    |

- The mp4 and mov files also carried a data stream that ffprobe could not name. The sound followed the container when no `AudioCodec` was set: `pcm_s24le` in mov and mkv, `flac` in mp4.
- The DNxHR label says 12-bit and ffprobe read `yuv422p`, which is 8-bit 4:2:2. The label and the file disagree; the file decides.
- After the alpha job, `SetRenderSettings({"ExportAlpha": False})` answered True while the alpha codec was still selected. On H.264 the same call answered False in another run.
- The GIF probed 0.16 s long for a 2 s timeline, and the cause was not isolated: count its frames before calling a GIF right. ffprobe and ffmpeg cannot read an animated WebP made by ffmpeg libwebp_anim (0x0, N/A, decode error); Pillow opens it and counts frames (2026-11-19). The GIF cause stays open; an ffmpeg-made 2 s GIF probes 2.000 s with 66 frames.
- The lists of mov and mkv are cut in the sweep rows. Besides the ids above, mov offers `ProRes422`, `ProRes422LT` and `ProRes422P` (Proxy); mkv offers ProRes and AV1 entries. Read the live list before choosing.

## Sound in video containers

A render inherits the project's last `AudioCodec`, here `flac`, which gives an MP4 that many players reject (render-settings-persist-in-project). Set the sound explicitly for every render, as `prores_master` does (`lpcm`, 24-bit, 48 kHz).

| Asked                                                                                       | Answer                                 | What the file held                                                                                      |
| ------------------------------------------------------------------------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| `AudioCodec` `aac`, `AAC` or `Aac` in mp4 or mov, with H.264, H.265 or ProRes, 16 or 24 bit | False                                  | the previous codec stayed (`flac` in mp4); `SetCurrentRenderFormatAndCodec('mp4', 'aac')` was False too |
| `mp3`                                                                                       | True, and the queued record said `mp3` | `pcm_s24be` in one mp4 (render-audio-codec-true-but-pcm)                                                |
| `lpcm` in mp4                                                                               | True                                   | not rendered, per the ledger; the codec the file held instead was not recorded                          |
| `lpcm` in mov                                                                               | True                                   | `pcm_s24le`, which every mov carries by default                                                         |
| `flac` in mp4                                                                               | True                                   | `flac`, the only value that took effect in a video container                                            |

`GetAudioRenderCodecs` lists AAC all the same (mp4: AAC and FLAC; mov: AAC, Linear PCM and MP3; render-aac-not-selectable). For an AAC deliverable, render `flac` and remux; the video packets are copied untouched (`ffmpeg -i rendered.mp4 -c:v copy -c:a aac -b:a 192k deliver.mp4`, tested with 90 packets in and 90 out). That step belongs to `resolve-deliver`, with the loudness gain: Resolve's masters are quiet, -19.3 and -18.6 LUFS in the reel (deliver-rendered-master-is-quiet). A setter's answer is never the evidence (python-setter-return-values-lie, verify-settings-do-not-prove-the-file).

## What SetRenderSettings does with keys

- It answers True or False only and never names the key it refused (render-settings-true-false-only). Apply keys one at a time to find the culprit; a probe in the sweep did exactly that.
- A key Resolve does not know, alone, answers False. Inside a dict with valid keys it answers True and the valid keys are applied: `{"TargetDir": ..., "CustomName": ..., "NoSuchKey": 1}` answered True and the queued job read the new folder and file name. A misspelled key is therefore silent; the queued record is the net.
- `FormatWidth` as text `"abc"` and `VideoQuality` `'Ultra'` answered False; `FormatWidth` 99999 answered True and did nothing.
- A key set earlier stays. That is measured for format, codec and sound; the marks and `SelectAllFrames` are assumed to stay too, so a script sets them in every render. It puts `mp4/H264_NVIDIA` with video, audio and all frames back afterwards, as the sweep did. No getter reads the settings, so the job's record is the only readback.
- `ReplaceExistingFilesInPlace` exists in the stubs and was never exercised: never set it. `UseUniqueFilenames` is pinned False by `prores_master`. The rule stands: a new file name per render, nothing overwritten.

## Image sequences

The matrix rendered a short range with `SelectAllFrames` False and `MarkIn` and `MarkOut`; with `SelectAllFrames` True the marks are ignored (the stub's own doc), so a sequence of the whole timeline would be one file per frame, 60 files for these 2 s (UNTESTED). The marks are absolute frames: the timeline starts at frame 108000 at 30 fps (01:00:00:00), the matrix used 108010 to 108012, and the three files carry those numbers as suffixes (`NAME_00108010.jpg` and so on).

| Container and codec id | What ffprobe read of one file | Size of 3 files |
| ---------------------- | ----------------------------- | --------------- |
| jpg `YUV420_8`         | `mjpeg yuvj420p`              | 0.5 MB          |
| png `RGB8`             | `png rgb24`                   | 3.3 MB          |
| tif `RGB16`            | `tiff rgb48le`                | 12.4 MB         |
| exr `RGBHalf`          | `exr gbrpf32le`               | 12.5 MB         |
| dpx `RGB10`            | `dpx gbrp10le`                | 8.3 MB          |

The `25/1` rate ffprobe printed is its own default for a single image, not the timeline's. `dvrkit.renders.Renderer` renders the whole timeline only and refuses a record with other marks, so a sequence needs a probe script on the same calls; none is shipped, and a sequence is UNTESTED through any script of the plugin. A single still of a finished master is better cut from the file with ffmpeg (`audio-and-clips.md`).

## AV1, APV, AVI and the rest

- AV1 is listed for mp4 and mkv, and selecting either NVIDIA id answered False. An earlier note listed AV1 encoders for mp4 and mov, so the two are unsettled (render-av1-listed-not-selectable, UNTESTED). Use H.265 and probe the file.
- AVI is listed, but `GetRenderCodecs('avi')` offers only GoPro CineForm, Grass Valley HQ and HQX at fixed landscape sizes (720x480 up to 1920x1080), and uncompressed RGB and YUV 4:2:2, listed and not rendered. There is no H.264, MPEG-4 or MJPEG, and uncompressed 4:2:2 at 1080x1920 is about 4.1 MB a frame by arithmetic. Render a ProRes master and encode the AVI with ffmpeg (`-f avi`; render-avi-codec-list).
- APV and the other rows above are measured for 2 s only. Whether a player or an editor opens the APV file was not tested.

## Not covered

- Bitrate, `VideoQuality`, `EncodingProfile`, `MultiPassEncode` and `NetworkOptimization`: the keys exist in the stubs, none was rendered with a value.
- HDR, Dolby Vision, other colour spaces and `ColorSpaceTag` or `GammaTag` outside `Same as Project`.
- Surround or multichannel sound; every file above is stereo.
- Another GPU, or no GPU: the encoders and the AV1 answer may differ.
- Render time for long or heavy timelines. The matrix is 2 s; the reel's 26 s master took 7.4 to 8.1 s.
